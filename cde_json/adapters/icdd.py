# SPDX-License-Identifier: Apache-2.0
"""ISO 21597-1/2 ICDD (.icdd) ZIP container reader."""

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
        payload_hashes_by_rel: dict[str, tuple[str, int]] = {}
        payload_hashes_by_name: dict[str, list[tuple[str, int]]] = {}
        for name in names:
            if name.startswith("Payload documents/") and not name.endswith("/"):
                raw = zf.read(name)
                digest_pair = (hashlib.sha256(raw).hexdigest(), len(raw))
                rel_key = name[len("Payload documents/"):]
                payload_hashes_by_rel[rel_key] = digest_pair
                payload_hashes_by_name.setdefault(Path(name).name, []).append(digest_pair)

        def _lookup_payload(fname: str) -> tuple[str, int | None]:
            norm = fname.replace("\\", "/").lstrip("/")
            if norm.startswith("Payload documents/"):
                norm = norm[len("Payload documents/"):]
            if norm in payload_hashes_by_rel:
                return payload_hashes_by_rel[norm]
            by_base = payload_hashes_by_name.get(Path(norm).name, [])
            if len(by_base) == 1:
                return by_base[0]
            return ("", None)

        index_name = next((n for n in names if n.lower() == "index.rdf"), None)
        root = None
        if not index_name:
            warnings.append(f"{source_id}:missing_index_rdf")
        else:
            try:
                root = ET.fromstring(zf.read(index_name))
            except ET.ParseError as exc:
                # same handling as a broken linkset: report it and keep the other sources of the run
                warnings.append(f"{source_id}:{index_name}:xml_parse_error:{exc}")
        if root is not None:
            for elem in root.iter():
                if _local(elem.tag) in ("InternalDocument", "ExternalDocument", "Document"):
                    doc_id = _attr_any(elem, "about") or _attr_any(elem, "ID")
                    filename = ""
                    version_id = "1"
                    name_val = ""
                    status_val = ""
                    description = ""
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
                        elif lt == "status" and not status_val:
                            status_val = txt
                        elif lt == "description":
                            description = txt
                    cid = normalize_container_id(doc_id.split("#")[-1] if "#" in doc_id else doc_id, filename)
                    norm_status, norm_suit = normalize_iso19650_status(status_val)
                    created_ts, _ = normalize_timestamp(created_val)
                    sha256, bsize = _lookup_payload(filename)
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
                            unmapped_vendor_fields={
                                "_title_observed": name_val or filename,
                                **({"description": description} if description else {}),
                            },
                        )
                    )

        for ls_name in sorted(n for n in names if n.startswith("Payload triples/") and n.lower().endswith(".rdf")):
            try:
                ls_root = ET.fromstring(zf.read(ls_name))
            except ET.ParseError as exc:
                warnings.append(f"{source_id}:{ls_name}:xml_parse_error:{exc}")
                continue
            # Pass 1: index LinkElement nodes -> resolved document#identifier target
            link_elements: dict[str, str] = {}
            for elem in ls_root.iter():
                if _local(elem.tag) == "LinkElement":
                    le_id = (_attr_any(elem, "about") or _attr_any(elem, "ID")).split("#")[-1]
                    doc_ref = ""
                    ident = ""
                    for ch in elem.iter():
                        clt = _local(ch.tag)
                        if clt == "hasDocument":
                            doc_ref = (_attr_any(ch, "resource") or (ch.text or "").strip()).split("#")[-1]
                        elif clt in ("identifier", "uri", "queryExpression"):
                            val = (ch.text or "").strip()
                            if val:
                                ident = val
                    if le_id and doc_ref:
                        link_elements[le_id] = f"{doc_ref}#{ident}" if ident else doc_ref

            def _resolve_le(ch: ET.Element) -> str:
                res = (_attr_any(ch, "resource") or (ch.text or "").strip()).split("#")[-1]
                if res:
                    return link_elements.get(res, res)
                # Nested inline LinkElement
                doc_ref = ""
                ident = ""
                for sub in ch.iter():
                    slt = _local(sub.tag)
                    if slt == "hasDocument":
                        doc_ref = (_attr_any(sub, "resource") or (sub.text or "").strip()).split("#")[-1]
                    elif slt in ("identifier", "uri", "queryExpression") and (sub.text or "").strip():
                        ident = (sub.text or "").strip()
                if doc_ref:
                    return f"{doc_ref}#{ident}" if ident else doc_ref
                return ""

            for elem in ls_root.iter():
                lt = _local(elem.tag)
                if "Link" in lt and lt not in ("Linkset", "LinkElement"):
                    from_refs: list[str] = []
                    to_refs: list[str] = []
                    undirected_refs: list[str] = []
                    for ch in elem:
                        clt = _local(ch.tag)
                        if clt == "hasFromLinkElement":
                            r = _resolve_le(ch)
                            if r:
                                from_refs.append(r)
                        elif clt == "hasToLinkElement":
                            r = _resolve_le(ch)
                            if r:
                                to_refs.append(r)
                        elif clt in ("hasLinkElement", "hasDocument"):
                            r = _resolve_le(ch)
                            if r:
                                undirected_refs.append(r)
                    pairs: list[tuple[str, str]] = []
                    if from_refs and to_refs:
                        for fr in from_refs:
                            for tr in to_refs:
                                pairs.append((fr, tr))
                    elif len(undirected_refs) >= 2:
                        pairs.append((undirected_refs[0], undirected_refs[1]))
                    for src_ref, dst_ref in pairs:
                        links.append(
                            SemanticLink(
                                source_id=src_ref,
                                target_id=dst_ref,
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
