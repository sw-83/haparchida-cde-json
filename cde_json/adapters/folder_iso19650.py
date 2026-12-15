# SPDX-License-Identifier: Apache-2.0
"""ISO 19650 and German studio folder-tree scanner with SHA-256 hashing."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re

from cde_json.models import CdeSource, RevisionRecord
from cde_json.normalize import (
    DISCIPLINE_ALIASES,
    normalize_container_id,
    normalize_discipline,
    normalize_iso19650_status,
    sha256_file,
    utc_now_iso,
)

ISO19650_FILENAME_RE = re.compile(
    r"^(?P<project>[A-Z0-9]+)-(?P<org>[A-Z0-9]+)-(?P<vol>[A-Z0-9]+)-(?P<lvl>[A-Z0-9]+)-(?P<type>[A-Z0-9]+)-(?P<role>[A-Z0-9]+)-(?P<num>[A-Z0-9]+)(?:[_-](?P<rev>[PC]\d+(?:\.\d+)?|Rev[A-Z0-9]+))?$",
    re.I,
)
GERMAN_REV_RE = re.compile(r"(?:[_-](?:Index|Rev|V)[_-]?([A-Z0-9.]+))$", re.I)


def ingest_iso19650_folder(
    folder: str | Path,
    cde_source_id: str | None = None,
    observed_at: str | None = None,
    fixed_mtime: str | None = None,
) -> tuple[CdeSource, list[RevisionRecord], list[str]]:
    """Scan a local project folder tree, computing SHA-256 and inferring ISO 19650 metadata."""
    root = Path(folder)
    source_id = cde_source_id or f"cde_folder_{root.name}"
    obs_ts = observed_at or utc_now_iso()
    revisions: list[RevisionRecord] = []
    warnings: list[str] = []
    seen_hashes: dict[str, str] = {}

    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = path.relative_to(root)
        stem = path.stem
        digest = sha256_file(str(path))
        size = path.stat().st_size
        mtime = (
            fixed_mtime
            if fixed_mtime
            else datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        )

        if digest in seen_hashes:
            warnings.append(f"duplicate_binary:{rel.as_posix()}=={seen_hashes[digest]}")
        else:
            seen_hashes[digest] = rel.as_posix()

        # Infer CDE status from parent directory names (e.g., 01_WIP, 02_Shared, 03_Published, 04_Archived)
        folder_context = " ".join(rel.parts[:-1])
        norm_status, norm_suit = normalize_iso19650_status(folder_context, from_folder=True)

        m = ISO19650_FILENAME_RE.match(stem)
        if m:
            container_id = f"{m.group('project')}-{m.group('org')}-{m.group('vol')}-{m.group('lvl')}-{m.group('type')}-{m.group('role')}-{m.group('num')}"
            rev_id = m.group("rev") or "P01"
            discipline = normalize_discipline(m.group("role")) or normalize_discipline(m.group("org"))
            level = m.group("lvl")
            doc_type = m.group("type")
            raw_org = m.group("org").upper()
            # Avoid polluting stakeholder organization names with bare discipline codes like 'ARC'
            org = raw_org if raw_org.lower() not in DISCIPLINE_ALIASES else ""
            if norm_status == "Unknown":
                if re.fullmatch(r"C\d+(?:\.\d+)?", rev_id, re.I):
                    norm_status = "Published"
                elif re.fullmatch(r"P\d+(?:\.\d+)?", rev_id, re.I):
                    norm_status = "Shared"
                else:
                    norm_status, norm_suit = normalize_iso19650_status(rev_id)
        else:
            container_id = normalize_container_id(None, path.name)
            rm = GERMAN_REV_RE.search(stem)
            rev_id = rm.group(1) if rm else "R01"
            discipline = ""
            level = ""
            doc_type = path.suffix.lstrip(".").upper()
            org = ""

        revisions.append(
            RevisionRecord(
                revision_id=rev_id,
                container_id=container_id,
                cde_source_id=source_id,
                source_adapter="folder_iso19650",
                filename=path.name,
                sha256=digest,
                byte_size=size,
                status=norm_status,
                suitability=norm_suit,
                raw_status=folder_context,
                discipline=discipline,
                level=level,
                document_type=doc_type,
                uploaded_at=mtime,
                uploaded_by=org,
                provenance={
                    "relative_path": {
                        "value": rel.as_posix(),
                        "raw_value": rel.as_posix(),
                        "source_adapter": "folder_iso19650",
                        "cde_source_id": source_id,
                        "observed_at": obs_ts,
                    }
                },
            )
        )

    cde_source = CdeSource(
        cde_source_id=source_id,
        adapter="folder_iso19650",
        vendor_profile="iso19650_folder_tree",
        source_uri=root.name,
        ingested_at=obs_ts,
        record_count=len(revisions),
    )
    return cde_source, revisions, warnings
