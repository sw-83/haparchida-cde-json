# SPDX-License-Identifier: Apache-2.0
"""Native buildingSMART openCDE Documents API & BCF API adapter.

References:
- Oraskari, Schulz, Werbrouck & Beetz (2022), 10.7146/aul.455.c200
- DIN SPEC 91391-2 / buildingSMART openCDE Documents API & BCF API
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
import urllib.request

from cde_json.models import BcfIssueRecord, CdeSource, RevisionRecord
from cde_json.normalize import (
    infer_discipline_from_container_id,
    normalize_container_id,
    normalize_discipline,
    normalize_iso19650_status,
    normalize_timestamp,
    utc_now_iso,
)

KNOWN_META_KEYS = {
    "container_id",
    "revision",
    "status",
    "suitability",
    "phase",
    "discipline",
    "level",
    "document_type",
    "creation_date",
    "approval_date",
    "title",
    "author",
    "reviewer",
    "approver",
    "review_outcome",
    "review_comments",
}


def parse_opencde_payload(
    payload: dict[str, Any],
    cde_source_id: str = "cde_opencde",
    source_uri: str = "opencde_snapshot.json",
    observed_at: str | None = None,
) -> tuple[CdeSource, list[RevisionRecord], list[BcfIssueRecord], list[str]]:
    """Parse a native buildingSMART openCDE Documents API + BCF API JSON payload."""
    obs_ts = observed_at or utc_now_iso()
    revisions: list[RevisionRecord] = []
    bcf_issues: list[BcfIssueRecord] = []
    warnings: list[str] = []
    phases_seen: set[str] = set()

    docs = payload.get("documents", [])
    if not docs and isinstance(payload.get("document_versions"), list):
        docs = payload["document_versions"]

    unmapped_keys_seen: list[str] = []
    mapped_keys_seen: set[str] = set()

    for idx, doc in enumerate(docs, start=1):
        if not isinstance(doc, dict):
            continue
        meta_list = doc.get("document_metadata", [])
        meta: dict[str, Any] = {}
        if isinstance(meta_list, list):
            for entry in meta_list:
                if isinstance(entry, dict) and entry.get("name"):
                    meta[str(entry["name"]).lower()] = entry.get("value")
        elif isinstance(meta_list, dict):
            meta = {str(k).lower(): v for k, v in meta_list.items()}

        for k in meta.keys():
            if k in KNOWN_META_KEYS:
                mapped_keys_seen.add(k)
            elif k not in unmapped_keys_seen:
                unmapped_keys_seen.append(k)

        file_desc = doc.get("file_description", {}) if isinstance(doc.get("file_description"), dict) else {}
        filename = str(file_desc.get("name") or doc.get("filename") or "").strip()
        raw_cid = str(
            doc.get("container_id")
            or meta.get("container_id")
            or doc.get("document_id")
            or doc.get("version_id")
            or ""
        ).strip()
        container_id = normalize_container_id(raw_cid, filename)
        rev_id = str(doc.get("version_number") or doc.get("version_index") or meta.get("revision") or f"V{idx:02d}").strip()
        raw_status = str(meta.get("status") or doc.get("status") or "").strip()
        raw_suit = str(meta.get("suitability") or doc.get("suitability") or "").strip()
        norm_status, norm_suit = normalize_iso19650_status(raw_status, raw_suit)
        phase = str(meta.get("phase") or doc.get("phase") or "").strip()
        if phase:
            phases_seen.add(phase)
        disc = normalize_discipline(str(meta.get("discipline") or doc.get("discipline") or "")) or infer_discipline_from_container_id(container_id)
        level = str(meta.get("level") or doc.get("level") or "").strip()
        doc_type = str(meta.get("document_type") or doc.get("document_type") or "").strip()

        uploaded_at, w1 = normalize_timestamp(doc.get("creation_date") or meta.get("creation_date"))
        approved_at, w2 = normalize_timestamp(meta.get("approval_date") or doc.get("approval_date"))
        for w in (w1, w2):
            if w:
                warnings.append(f"{cde_source_id}:doc{idx}:{w}")

        unmapped = {k: v for k, v in meta.items() if k not in KNOWN_META_KEYS and v not in (None, "")}
        title = str(doc.get("title") or meta.get("title") or filename or container_id).strip()
        if title:
            unmapped["_title_observed"] = title

        sha256_val = str(file_desc.get("sha256") or doc.get("sha256") or "").strip().lower()
        size_val = file_desc.get("size_in_bytes")
        byte_size = int(size_val) if isinstance(size_val, int) else None

        revisions.append(
            RevisionRecord(
                revision_id=rev_id,
                container_id=container_id,
                cde_source_id=cde_source_id,
                source_adapter="opencde_api",
                filename=filename,
                sha256=sha256_val,
                byte_size=byte_size,
                status=norm_status,
                suitability=norm_suit,
                raw_status=raw_status,
                phase=phase,
                discipline=disc,
                level=level,
                document_type=doc_type,
                uploaded_at=uploaded_at,
                approved_at=approved_at,
                uploaded_by=str(doc.get("creation_author") or meta.get("author") or "").strip(),
                reviewed_by=str(meta.get("reviewer") or "").strip(),
                approved_by=str(meta.get("approver") or "").strip(),
                review_outcome=str(meta.get("review_outcome") or "").strip(),
                review_comments=str(meta.get("review_comments") or "").strip(),
                source_document_id=str(doc.get("version_id") or doc.get("document_id") or "").strip(),
                provenance={
                    "status": {
                        "value": norm_status,
                        "raw_value": raw_status,
                        "source_adapter": "opencde_api",
                        "cde_source_id": cde_source_id,
                        "observed_at": obs_ts,
                    },
                    "opencde_standard": {
                        "value": payload.get("opencde_version", "1.0"),
                        "source_adapter": "opencde_api",
                        "cde_source_id": cde_source_id,
                        "observed_at": obs_ts,
                    },
                },
                unmapped_vendor_fields=unmapped,
            )
        )

    for topic in payload.get("bcf_topics", []):
        if not isinstance(topic, dict):
            continue
        created, _ = normalize_timestamp(topic.get("creation_date"))
        modified, _ = normalize_timestamp(topic.get("modified_date"))
        due, _ = normalize_timestamp(topic.get("due_date"))
        bcf_issues.append(
            BcfIssueRecord(
                topic_guid=str(topic.get("guid") or "").strip(),
                title=str(topic.get("title") or "").strip(),
                description=str(topic.get("description") or "").strip(),
                status=str(topic.get("topic_status") or "Open").strip(),
                priority=str(topic.get("priority") or "").strip(),
                topic_type=str(topic.get("topic_type") or "").strip(),
                stage=str(topic.get("stage") or "").strip(),
                assigned_to=str(topic.get("assigned_to") or "").strip(),
                creation_author=str(topic.get("creation_author") or "").strip(),
                creation_date=created,
                modified_date=modified,
                due_date=due,
                labels=[str(x) for x in topic.get("labels", [])],
                affected_ifc_guids=[str(x) for x in topic.get("affected_ifc_guids", [])],
                linked_container_ids=[str(x) for x in topic.get("linked_container_ids", [])],
                comments=topic.get("comments", []) if isinstance(topic.get("comments"), list) else [],
                cde_source_id=cde_source_id,
                source_adapter="opencde_api",
            )
        )

    cde_source = CdeSource(
        cde_source_id=cde_source_id,
        adapter="opencde_api",
        vendor_profile="buildingSMART_openCDE_v1",
        source_uri=source_uri,
        active_phases=sorted(phases_seen),
        ingested_at=obs_ts,
        record_count=len(revisions) + len(bcf_issues),
        mapped_columns=sorted(mapped_keys_seen),
        unmapped_columns=unmapped_keys_seen,
    )
    return cde_source, revisions, bcf_issues, warnings


def ingest_opencde_snapshot(
    path: str | Path,
    cde_source_id: str | None = None,
    observed_at: str | None = None,
) -> tuple[CdeSource, list[RevisionRecord], list[BcfIssueRecord], list[str]]:
    """Ingest a local native openCDE Documents/BCF API JSON snapshot."""
    file_path = Path(path)
    payload = json.loads(file_path.read_text(encoding="utf-8"))
    return parse_opencde_payload(
        payload,
        cde_source_id=cde_source_id or f"cde_opencde_{file_path.stem}",
        source_uri=file_path.name,
        observed_at=observed_at,
    )


class _TokenStaysHome(urllib.request.HTTPRedirectHandler):
    """Follow a redirect to another server without the access token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urlsplit(new.full_url)[:2] != urlsplit(req.full_url)[:2]:
            new.remove_header("Authorization")
        return new


def fetch_opencde_readonly(
    base_url: str,
    project_id: str,
    token_env_var: str = "OPENCDE_BEARER_TOKEN",
    timeout_s: int = 15,
) -> dict[str, Any]:
    """Strictly read-only GET snapshot fetcher for a live openCDE Documents/BCF endpoint."""
    token = os.environ.get(token_env_var, "").strip()
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    url = f"{base_url.rstrip('/')}/projects/{project_id}/documents"
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.build_opener(_TokenStaysHome).open(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))
