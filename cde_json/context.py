# SPDX-License-Identifier: Apache-2.0
"""Non-destructive `--context <registry.json>` feedback reader for haparchida-cde-json.

Reads `haparchida.registry/1`, validates it against `context_v1.schema.json`, never
overwrites observed CDE values, and returns:
  - `context_meta` for `card.context` (`registry_sha256`, `registry_generated_at`)
  - `context_fills` (gap fills for missing CDE container attributes)
  - `cross_checks` (open registry questions touching containers in this spine)
  - `context_claims_by_ref` (claims carrying `origin: "context"` — echo-loop safe)
  - `warnings` (e.g. `context_stale` when the registry has no link for this CDE source or links another version)
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from cde_json.contract import card_check
from cde_json.models import ProjectSpine

_FILLABLE_STATES = {"agreed", "decided", "single_source", "proposed_verified"}
_FILLABLE_CONF = {"exact", "high", "medium"}
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_TOOL = "haparchida-cde-json"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_CONTAINER_FIELD_MAP = {
    "title": "title",
    "discipline": "discipline",
    "document_type": "document_type",
    "level_code": "level",
    "phase": "current_phase",
}


def _valid_context_str(key: str, val: Any) -> bool:
    if not isinstance(val, str) or not val.strip():
        return False
    if _EMAIL_RE.search(val) or card_check.has_local_path(val):
        return False
    vocab = card_check.vocab()
    spec = vocab["claim_keys"].get(key)
    if spec is None:
        return True
    kind = spec.get("type")
    if kind == "enum":
        return val in vocab[spec["table"]]["enum"]
    if kind == "pattern":
        return re.fullmatch(vocab[spec["table"]]["pattern"], val) is not None
    return True


def _esc_ptr(token: str) -> str:
    return token.replace("~", "~0").replace("/", "~1")


def _source_link_warning(registry: dict[str, Any], input_records: list[dict[str, Any]] | None) -> str | None:
    """`context_stale` text when the registry does not know this CDE source, else None.

    The current source is the bundle hash the card will carry (same inputs filter as
    card_writer). The registry knows it when a `cards` entry or an entity link from this
    tool has the same source sha256 or card_id. A registry that is merely older than this
    run is normal and gives no warning.
    """
    shas = [
        str(rec.get("sha256") or "").strip().lower()
        for rec in input_records or []
        if isinstance(rec, dict) and str(rec.get("filename") or "").strip()
    ]
    shas = [s for s in shas if _SHA_RE.match(s)]
    cur_sha = card_check.bundle_sha256(shas) if shas else ""
    cur_cid = card_check.card_id(_TOOL, cur_sha) if cur_sha else ""

    linked_shas: set[str] = set()
    linked_ids: set[str] = set()
    for card in registry.get("cards") or []:
        if not isinstance(card, dict):
            continue
        if card.get("converter") != _TOOL and not str(card.get("producer") or "").startswith(_TOOL + "@"):
            continue
        sha = str((card.get("source") or {}).get("sha256") or "").lower()
        if sha:
            linked_shas.add(sha)
        if card.get("card_id"):
            linked_ids.add(str(card["card_id"]))
    for ent in registry.get("entities") or []:
        for lk in (ent.get("links") or []) if isinstance(ent, dict) else []:
            if isinstance(lk, dict) and lk.get("tool") == _TOOL and lk.get("card_id"):
                linked_ids.add(str(lk["card_id"]))

    if not linked_shas and not linked_ids:
        return "context_stale: the supplied registry has no link for this CDE source (no haparchida-cde-json card)"
    if cur_sha and cur_sha not in linked_shas and cur_cid not in linked_ids:
        known = ", ".join(sorted(s[:12] for s in linked_shas)) or ", ".join(sorted(linked_ids))
        return f"context_stale: registry was built from another CDE source ({known}); current inputs hash to {cur_sha[:12]}"
    return None


def apply_registry_context(
    spine: ProjectSpine,
    context_path: str | Path,
    *,
    input_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Load `haparchida.registry/1` and compute non-destructive `context_fills` and `cross_checks`.

    `input_records` are the pipeline's input file records (filename, sha256); they identify
    the current CDE source for the `context_stale` check.
    """
    p = Path(context_path)
    if not p.is_file():
        raise FileNotFoundError(f"Context registry file not found: {p}")

    registry = json.loads(p.read_text(encoding="utf-8"))
    errors = card_check.validate_context(registry)
    if errors:
        raise ValueError("Invalid --context registry: " + "; ".join(errors[:5]))

    reg_sha = card_check.sha256_file(p)
    reg_ts = str((registry.get("producer") or {}).get("generated_at") or "")
    context_meta = {"registry_sha256": reg_sha, "registry_generated_at": reg_ts}
    warnings: list[str] = []

    # Stale only when the registry does not know this source (or knows another version of it),
    # not merely because the registry is older than this run.
    stale = _source_link_warning(registry, input_records)
    if stale:
        warnings.append(stale)

    entities_by_key = {e["key"]: e for e in (registry.get("entities") or []) if isinstance(e, dict) and e.get("key")}
    context_fills: list[dict[str, Any]] = []
    context_claims_by_ref: dict[str, list[dict[str, Any]]] = {}
    matched_keys: set[str] = set()

    for c in spine.containers:
        ekey = f"container:{card_check.container_key(c.container_id)}"
        ent = entities_by_key.get(ekey)
        if not ent:
            continue
        matched_keys.add(ekey)
        resolved = ent.get("resolved") or {}
        for claim_key, attr_name in _CONTAINER_FIELD_MAP.items():
            current_val = str(getattr(c, attr_name, "") or "").strip()
            if current_val and not (attr_name == "title" and current_val == c.container_id):
                continue  # CARD_SPEC rule 2: never overwrite observed values
            slot = resolved.get(claim_key)
            if not isinstance(slot, dict):
                continue
            if slot.get("state") not in _FILLABLE_STATES:
                continue
            conf = slot.get("confidence") or "medium"
            if conf not in _FILLABLE_CONF:
                continue
            val = slot.get("value")
            if not _valid_context_str(claim_key, val):
                continue
            context_fills.append({
                "container_id": c.container_id,
                "field": attr_name,
                "claim_key": claim_key,
                "value": val,
                "state": slot.get("state"),
                "confidence": conf,
                "source_registry_sha256": reg_sha,
            })
            context_claims_by_ref.setdefault(ekey, []).append({
                "key": claim_key,
                "value": val,
                "raw": val,
                "origin": "context",
                "method": "context:registry.resolved",
                "evidence": f"registry:/entities/{_esc_ptr(ekey)}/resolved/{claim_key}",
                "confidence": conf,
            })

    if spine.containers and not matched_keys:
        warnings.append("context_stale: no containers in this CDE run were found in the supplied registry")

    cross_checks: list[dict[str, Any]] = []
    for q in registry.get("open_questions") or []:
        if not isinstance(q, dict):
            continue
        subj = str(q.get("subject") or q.get("entity") or "")
        if subj in matched_keys or q.get("kind") in ("georeferencing_mismatch", "validation_failure"):
            cross_checks.append({
                "question_id": q.get("id") or q.get("question_id"),
                "kind": q.get("kind"),
                "subject": subj,
                "key": q.get("key"),
                "state": q.get("state", "open"),
                "title": q.get("title", ""),
            })

    return {
        "context_meta": context_meta,
        "context_fills": context_fills,
        "cross_checks": cross_checks,
        "context_claims_by_ref": context_claims_by_ref,
        "warnings": warnings,
    }
