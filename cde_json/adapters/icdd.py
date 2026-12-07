# SPDX-License-Identifier: Apache-2.0
"""ISO 21597-1/2 ICDD (.icdd) ZIP container reader (Hagedorn, 2023; Francis et al., 2025)."""

from __future__ import annotations

import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from cde_json.models import CdeSource, RevisionRecord, SemanticLink
from cde_json.normalize import (
    infer_discipline_from_container_id,
    normalize_container_id,
    normalize_iso19650_status,
    normalize_timestamp,
    utc_now_iso,
)


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _attr_any(elem: ET.Element, suffix: str) -> str:
    for k, v in elem.attrib.items():
        if k == suffix or k.endswith("}" + suffix):
            return v.strip()
    return ""


def ingest_icdd_archive(
    path: str | Path,
    cde_source_id: str | None = None,
    observed_at: str | None = None,
) -> tuple[CdeSource, list[RevisionRecord], list[SemanticLink], list[str]]:
    """Read an ISO 21597 .icdd archive (index.rdf + Payload documents + Payload triples linksets)."""
    file_path = Path(path)
    source_id = cde_source_id or f"icdd_{file_path.stem}"
    obs_ts = observed_at or utc_now_iso()
    revisions: list[RevisionRecord] = []
    links: list[SemanticLink] = []
    warnings: list[str] = []

    with zipfile.ZipFile(file_path, "r") as zf:
        names = zf.namelist()
        payload_hashes: dict[str, tuple[str, int]] = {}
        for name in names:
            if name.startswith("Payload documents/") and not name.endswith("/"):
                raw = zf.read(name)
                payload_hashes[Path(name).name] = (hashlib.sha256(raw).hexdigest(), len(raw))

        index_name = next((n for n in names if n.lower() == "index.rdf"), None)
        if not index_name:
            warnings.append(f"{source_id}:missing_index_rdf")
        else:
            root = ET.fromstring(zf.read(index_name))
            for elem in root.iter():
                if _local(elem.tag) in ("InternalDocument", "ExternalDocument", "Document"):
                    doc_id = _attr_any(elem, "about") or _attr_any(elem, "ID")
                    filename = ""
                    version_id = "1"
                    name_val = ""
                    status_val = ""
                    created_val = ""
                    for ch in elem:
                        lt = _local(ch.tag)
                        txt = (ch.text or "").strip()
                        if lt == "filename":
                            filename = txt
                        elif lt == "versionID":
                            version_id = txt or version_id
                        elif lt == "name":
                            name_val = txt
                        elif lt == "creationDate":
                            created_val = txt
                        elif lt in ("status", "description") and not status_val:
                            status_val = txt
                    cid = normalize_container_id(doc_id.split("#")[-1] if "#" in doc_id else doc_id, filename)
                    norm_status, norm_suit = normalize_iso19650_status(status_val)
                    created_ts, _ = normalize_timestamp(created_val)
                    sha256, bsize = payload_hashes.get(Path(filename).name, ("", None))
                    revisions.append(
                        RevisionRecord(
                            revision_id=version_id,
                            container_id=cid,
                            cde_source_id=source_id,
                            source_adapter="icdd",
                            filename=filename,
                            sha256=sha256,
                            byte_size=bsize,
                            status=norm_status,
                            suitability=norm_suit,
                            raw_status=status_val,
                            discipline=infer_discipline_from_container_id(cid),
                            uploaded_at=created_ts,
                            source_document_id=doc_id,
                            provenance={
                                "icdd_document": {
                                    "value": doc_id,
                                    "source_adapter": "icdd",
                                    "cde_source_id": source_id,
                                    "observed_at": obs_ts,
                                }
                            },
                            unmapped_vendor_fields={"_title_observed": name_val or filename},
                        )
                    )

        for ls_name in sorted(n for n in names if n.startswith("Payload triples/") and n.lower().endswith(".rdf")):
            try:
                ls_root = ET.fromstring(zf.read(ls_name))
            except ET.ParseError as exc:
                warnings.append(f"{source_id}:{ls_name}:xml_parse_error:{exc}")
                continue
            for elem in ls_root.iter():
                lt = _local(elem.tag)
                if "Link" in lt and lt not in ("Linkset", "LinkElement"):
                    refs: list[str] = []
                    for ch in elem.iter():
                        if _local(ch.tag) in ("hasDocument", "hasLinkElement", "hasFromLinkElement", "hasToLinkElement"):
                            res = _attr_any(ch, "resource") or (ch.text or "").strip()
                            if res:
                                refs.append(res.split("#")[-1])
                    if len(refs) >= 2:
                        links.append(
                            SemanticLink(
                                source_id=refs[0],
                                target_id=refs[1],
                                relation=f"ICDD_{lt.upper()}",
                                source_type="Container",
                                target_type="Container",
                                provenance=f"{source_id}:{Path(ls_name).name}",
                                reason="ISO 21597 ICDD linkset triple",
                            )
                        )

    cde_source = CdeSource(
        cde_source_id=source_id,
        adapter="icdd",
        vendor_profile="ISO_21597_ICDD",
        source_uri=file_path.name,
        ingested_at=obs_ts,
        record_count=len(revisions),
    )
    return cde_source, revisions, links, warnings
