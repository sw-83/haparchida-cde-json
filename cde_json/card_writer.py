# SPDX-License-Identifier: Apache-2.0
"""Native `haparchida.card/1` writer for haparchida-cde-json.

Writes `<slug>.card.json` next to `<slug>.cde.json` using the bundled contract kit
(`cde_json.contract.card_check`). Zero imports from any other haparchida repository.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from cde_json import __version__
from cde_json.contract import card_check
from cde_json.models import ProjectSpine, safe_slug
from cde_json.normalize import ASSUMED_REVISION

SCHEMA = "cde.project/1"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_LEVEL_RE = re.compile(card_check.vocab()["level_code"]["pattern"])
_EMAIL_RE = card_check.EMAIL_RE
_METHOD_SAFE = re.compile(r"[^A-Za-z0-9_.:()*+/ -]")


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _safe_str(value: str) -> bool:
    return bool(value) and not _EMAIL_RE.search(value) and not card_check.has_local_path(value)


def _safe_raw(value: Any) -> Any:
    """Strip emails and local paths from raw values; of a path only the file name stays."""
    if not isinstance(value, str):
        return value
    return card_check.redact_local_paths(_EMAIL_RE.sub("[redacted-email]", value))


def _pointer(*parts: Any) -> str:
    escaped = [str(p).replace("~", "~0").replace("/", "~1") for p in parts]
    return "native:/" + "/".join(escaped)


def _claim(
    key: str,
    value: Any,
    raw: Any,
    *,
    method: str,
    evidence: str,
    confidence: str,
    origin: str = "observed",
    unit: str | None = None,
    qualifiers: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": key,
        "value": value,
        "raw": _safe_raw(raw),
        "origin": origin,
        "method": _METHOD_SAFE.sub("_", method),
        "evidence": evidence,
        "confidence": confidence,
    }
    if unit is not None:
        out["unit"] = unit
    if qualifiers:
        out["qualifiers"] = qualifiers
    return out


def _status_value(raw: Any) -> str | None:
    if raw is None or str(raw).strip() == "":
        return None
    return card_check.lookup("status", raw) or card_check.status_from_suitability(card_check.suitability_code(raw))


def _made_up(r: dict[str, Any]) -> set[str]:
    """Claim keys of a revision that the source does not state: an assumed label, a status read from the label."""
    provenance = r.get("provenance") or {}
    out = set()
    if (provenance.get("revision_id") or {}).get("note") == ASSUMED_REVISION:
        out.add("revision")
    if (provenance.get("status") or {}).get("source_adapter") == "inferred_from_revision_label":
        out.add("status")
    return out


def _container_claims(c: dict[str, Any], i: int) -> list[dict[str, Any]]:
    cid = _text(c.get("container_id"))
    out: list[dict[str, Any]] = []
    current = [r for r in c.get("revisions") or [] if r.get("revision_id") == c.get("current_revision")]
    made_up = set.intersection(*(_made_up(r) for r in current)) if current else set()

    def add(key: str, value: Any, raw: Any, field: str, confidence: str = "high", origin: str = "observed") -> None:
        if value is None or value == "":
            return
        if isinstance(value, str) and not _safe_str(value):
            return
        if key in made_up:
            confidence, origin = ("low" if key == "revision" else "medium"), "derived"
        out.append(
            _claim(
                key,
                value,
                raw,
                method=f"cde:containers.{field}",
                evidence=_pointer("containers", i, field),
                confidence=confidence,
                origin=origin,
            )
        )

    add("container_id", cid, c.get("container_id"), "container_id", "exact")
    iso = card_check.parse_iso19650(cid)
    if iso:
        add("iso19650.conformance", "7_field", cid, "container_id", "exact", "derived")
        for field, value in iso.items():
            if f"iso19650.{field}" in card_check.vocab()["claim_keys"]:
                add(f"iso19650.{field}", value, cid, "container_id", "exact", "derived")
    else:
        add("iso19650.conformance", "non_conforming", cid, "container_id", "high", "derived")

    title = _text(c.get("title"))
    if title and not _EMAIL_RE.search(title) and not card_check.has_local_path(title):
        add("title", title, c.get("title"), "title")
    add("revision", _text(c.get("current_revision")), c.get("current_revision"), "current_revision")
    add("status", _status_value(c.get("current_status")), c.get("current_status"), "current_status")
    add("suitability", card_check.suitability_code(c.get("current_suitability")), c.get("current_suitability"), "current_suitability")
    add("phase", _text(c.get("current_phase")), c.get("current_phase"), "current_phase")

    discipline = card_check.lookup("discipline", c.get("discipline"))
    if discipline:
        add("discipline", discipline, c.get("discipline"), "discipline")
    elif iso and iso.get("role"):
        add("discipline", card_check.discipline_from_role(iso["role"]), iso["role"], "container_id", "medium", "derived")

    doc_type = card_check.lookup("document_type", c.get("document_type"))
    if doc_type:
        add("document_type", doc_type, c.get("document_type"), "document_type")
    elif iso and iso.get("type"):
        add("document_type", card_check.document_type_from_iso_type(iso["type"]), iso["type"], "container_id", "medium", "derived")

    level = _text(c.get("level")).upper()
    if level and _LEVEL_RE.fullmatch(level) and level not in {"XX", "ZZ"}:
        add("level_code", level, c.get("level"), "level", "medium", "derived")
    return out


def _revision_claims(
    r: dict[str, Any],
    i: int,
    j: int,
    *,
    originator_org: str = "",
    provenance_salt: str = "",
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    made_up = _made_up(r)

    def add(
        key: str,
        value: Any,
        raw: Any,
        field: str,
        confidence: str = "high",
        qualifiers: dict[str, Any] | None = None,
        origin: str = "observed",
    ) -> None:
        if value is None or value == "":
            return
        if isinstance(value, str) and not _safe_str(value):
            return
        if key in made_up:
            confidence, origin = ("low" if key == "revision" else "medium"), "derived"
        out.append(
            _claim(
                key,
                value,
                raw,
                method=f"cde:revisions.{field}",
                evidence=_pointer("containers", i, "revisions", j, field),
                confidence=confidence,
                origin=origin,
                qualifiers=qualifiers,
            )
        )

    add("revision", _text(r.get("revision_id") or r.get("revision")), r.get("revision_id"), "revision_id")
    add("status", _status_value(r.get("status") or r.get("raw_status")), r.get("raw_status") or r.get("status"), "status")
    add("suitability", card_check.suitability_code(r.get("suitability")), r.get("suitability"), "suitability")
    add("phase", _text(r.get("phase")), r.get("phase"), "phase")

    sha = _text(r.get("sha256")).lower()
    if _SHA_RE.match(sha):
        add("artifact.sha256", sha, r.get("sha256"), "sha256", "exact")
    name = Path(_text(r.get("filename")).replace("\\", "/")).name
    if name and not _EMAIL_RE.search(name):
        add("artifact.filename", name, name, "filename")

    # a folder scan knows only when the file was last written on this disk: that is no upload date
    for key in ("approved_at",) if r.get("source_adapter") == "folder_iso19650" else ("uploaded_at", "approved_at"):
        value, qualifiers = card_check.normalize_timestamp(r.get(key))
        if value:
            if len(value) == 10:
                value = value + "T00:00:00"
                qualifiers = {**qualifiers, "tz": "unknown"}
            add(key, value, r.get(key), key, qualifiers=qualifiers)

    review_outcome = _text(r.get("review_outcome"))
    if review_outcome and not _EMAIL_RE.search(review_outcome) and not card_check.has_local_path(review_outcome):
        add("review_outcome", review_outcome, review_outcome, "review_outcome", "medium")

    # Provenance without personal data: org code + contractual role; the salted pseudonym hash
    # is added only with the user's own salt, because a public salt can be recomputed from a name list
    org = _text(r.get("organization") or originator_org)
    if org and not _EMAIL_RE.search(org) and not card_check.has_local_path(org):
        add("provenance.originator_org", org, org, "organization", "high", origin="derived")

    raw_approver = _text(r.get("approved_by"))
    raw_uploader = _text(r.get("uploaded_by"))
    explicit_role = _text(r.get("contractual_role")).lower()
    valid_roles = set(card_check.vocab()["contractual_role"]["enum"])
    if explicit_role in valid_roles:
        c_role = explicit_role
    elif raw_approver:
        c_role = "appointing_party"
    elif raw_uploader:
        c_role = "task_team"
    else:
        c_role = ""
    if c_role:
        add("provenance.contractual_role", c_role, c_role, "contractual_role", "medium", origin="derived")
        actor_raw = raw_approver or raw_uploader
        if actor_raw and provenance_salt:
            ahash = card_check.pseudonymize_actor(actor_raw, contractual_role=c_role, salt=provenance_salt)
            add(
                "provenance.actor_hash",
                ahash,
                "pseudonymized",
                "approved_by" if raw_approver else "uploaded_by",
                "high",
                origin="derived",
            )
    return out


def _issue_subjects(
    bcf_issues: list[dict[str, Any]],
    container_refs: set[str],
    *,
    provenance_salt: str = "",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    subjects: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    seen_refs: dict[str, dict[str, Any]] = {}
    for idx, issue in enumerate(bcf_issues):
        if not isinstance(issue, dict):
            continue
        guid = _text(issue.get("topic_guid"))
        if not _safe_str(guid):
            continue
        ref = f"issue:{guid}"
        claims: list[dict[str, Any]] = [
            _claim("issue.guid", guid, guid, method="cde:bcf.topic_guid", evidence=_pointer("bcf_issues", idx, "topic_guid"), confidence="exact")
        ]
        status = _text(issue.get("status"))
        if _safe_str(status):
            claims.append(_claim("issue.status", status, status, method="cde:bcf.status", evidence=_pointer("bcf_issues", idx, "status"), confidence="high"))
        priority = _text(issue.get("priority"))
        if _safe_str(priority):
            claims.append(_claim("issue.priority", priority, priority, method="cde:bcf.priority", evidence=_pointer("bcf_issues", idx, "priority"), confidence="high"))
        assigned = _text(issue.get("assigned_to"))
        if assigned:
            role = "task_team"
            claims.append(
                _claim("issue.assigned_role", role, "assigned", method="cde:bcf.assigned_role", evidence=_pointer("bcf_issues", idx, "assigned_to"), confidence="medium", origin="derived")
            )
            if provenance_salt:
                claims.append(
                    _claim(
                        "provenance.actor_hash",
                        card_check.pseudonymize_actor(assigned, contractual_role=role, salt=provenance_salt),
                        "pseudonymized",
                        method="cde:bcf.assigned_to",
                        evidence=_pointer("bcf_issues", idx, "assigned_to"),
                        confidence="high",
                        origin="derived",
                    )
                )
        if ref in seen_refs:
            existing_keys = {(c["key"], c["value"]) for c in seen_refs[ref]["claims"]}
            for c in claims:
                if (c["key"], c["value"]) not in existing_keys:
                    seen_refs[ref]["claims"].append(c)
        else:
            subj = {"ref": ref, "type": "issue", "claims": claims}
            seen_refs[ref] = subj
            subjects.append(subj)
        for cid in issue.get("linked_container_ids") or []:
            cref = f"container:{card_check.container_key(cid)}"
            if cref in container_refs:
                relations.append({"from": ref, "rel": "affects", "to": cref})
    return subjects, relations


def build_cde_card(
    spine: ProjectSpine,
    *,
    cde_json_path: Path,
    manifest_path: Path | None = None,
    input_records: list[dict[str, Any]] | None = None,
    generated_at: str | None = None,
    provenance_salt: str = "",
    context_meta: dict[str, str] | None = None,
    context_claims_by_ref: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Build and validate a `haparchida.card/1` bundle card for a CDE spine run."""
    data = spine.to_dict()
    subjects: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    container_subjects: dict[str, dict[str, Any]] = {}
    container_refs: set[str] = set()

    for i, c in enumerate(data.get("containers") or []):
        if not isinstance(c, dict) or not _text(c.get("container_id")):
            continue
        cid_key = card_check.container_key(c["container_id"])
        if not _safe_str(cid_key):
            continue
        cref = f"container:{cid_key}"
        container_refs.add(cref)
        iso = card_check.parse_iso19650(cid_key) or {}
        c_claims = _container_claims(c, i)
        if context_claims_by_ref and cref in context_claims_by_ref and cref not in container_subjects:
            c_claims.extend(context_claims_by_ref[cref])
        if cref in container_subjects:
            container_subjects[cref]["claims"].extend(c_claims)
        else:
            c_subj = {"ref": cref, "type": "container", "claims": c_claims}
            container_subjects[cref] = c_subj
            subjects.append(c_subj)

        rev_subjects: dict[str, dict[str, Any]] = {}
        for j, r in enumerate(c.get("revisions") or []):
            if not isinstance(r, dict):
                continue
            rev = _text(r.get("revision_id") or r.get("revision"))
            if not rev:
                continue
            rref = f"revision:{cid_key}/{rev}"
            r_claims = _revision_claims(
                r, i, j, originator_org=str(iso.get("originator") or ""), provenance_salt=provenance_salt
            )
            if rref in rev_subjects:
                rev_subjects[rref]["claims"].extend(r_claims)
            else:
                subj = {"ref": rref, "type": "revision", "claims": r_claims}
                rev_subjects[rref] = subj
                subjects.append(subj)
                relations.append({"from": rref, "rel": "revision_of", "to": cref})

    issue_subjs, issue_rels = _issue_subjects(
        data.get("bcf_issues") or [], container_refs, provenance_salt=provenance_salt
    )
    subjects.extend(issue_subjs)
    relations.extend(issue_rels)

    clean_inputs: list[dict[str, Any]] = []
    for rec in input_records or []:
        sha = _text(rec.get("sha256")).lower()
        fname = Path(_text(rec.get("filename")).replace("\\", "/")).name
        if _SHA_RE.match(sha) and fname:
            entry: dict[str, Any] = {
                "filename": fname,
                "sha256": sha,
                "role": _text(rec.get("role")) or "register",
            }
            if rec.get("profile"):
                entry["profile"] = _text(rec["profile"])
            clean_inputs.append(entry)

    if clean_inputs:
        bundle_hash = card_check.bundle_sha256(item["sha256"] for item in clean_inputs)
    else:
        bundle_hash = card_check.sha256_file(cde_json_path)

    outputs: list[dict[str, Any]] = [
        {"role": "native", "path": cde_json_path.name, "schema": SCHEMA}
    ]
    if manifest_path is not None and manifest_path.is_file():
        outputs.append({"role": "manifest", "path": manifest_path.name, "schema": "cde.manifest/1"})

    safe_warnings = [
        _safe_raw(w) for w in (spine.warnings or []) if isinstance(w, str) and w.strip()
    ]

    ts = card_check.resolve_generated_at(generated_at or spine.generated_at)
    card: dict[str, Any] = {
        "schema": card_check.CARD_SCHEMA_ID,
        "card_id": "",
        "producer": {
            "tool": "haparchida-cde-json",
            "version": __version__,
            "schema": SCHEMA,
            "generated_at": ts,
        },
        "source": {
            "kind": "bundle",
            "doc_id": "",
            "sha256": bundle_hash,
            "filename": cde_json_path.name,
            "size_bytes": cde_json_path.stat().st_size if cde_json_path.is_file() else None,
            "media_type": "application/json",
            "inputs": clean_inputs,
        },
        "outputs": outputs,
        "context": context_meta,
        "subjects": [s for s in subjects if s["claims"]],
        "relations": relations,
        "warnings": safe_warnings,
    }
    refs = {s["ref"] for s in card["subjects"]}
    card["relations"] = [r for r in card["relations"] if r["from"] in refs and r["to"] in refs]
    card_check.finalize_card(card)

    errors = card_check.validate_card(card)
    if errors:
        raise ValueError("Generated CDE card failed contract validation: " + "; ".join(errors[:5]))
    return card


def write_cde_card(
    spine: ProjectSpine,
    out_dir: str | Path,
    *,
    cde_json_path: Path,
    manifest_path: Path | None = None,
    input_records: list[dict[str, Any]] | None = None,
    generated_at: str | None = None,
    provenance_salt: str = "",
    context_meta: dict[str, str] | None = None,
    context_claims_by_ref: dict[str, list[dict[str, Any]]] | None = None,
) -> Path:
    """Write `<slug>.card.json` in `out_dir` and return its Path."""
    slug = safe_slug(spine.project_id)  # same helper as render.py: the card stays inside out_dir
    card = build_cde_card(
        spine,
        cde_json_path=cde_json_path,
        manifest_path=manifest_path,
        input_records=input_records,
        generated_at=generated_at,
        provenance_salt=provenance_salt,
        context_meta=context_meta,
        context_claims_by_ref=context_claims_by_ref,
    )
    card_path = Path(out_dir) / f"{slug}.card.json"
    card_path.write_text(card_check.json_text(card), encoding="utf-8")
    return card_path
