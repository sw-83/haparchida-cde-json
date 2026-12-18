# SPDX-License-Identifier: Apache-2.0
"""ISO 19650-4 5C Delivery Controlling (MIDP / TIDP evaluation).

Evaluates a `ProjectSpine` against an expected Master/Task Information Delivery Plan
(MIDP / TIDP) schedule in YAML or CSV across the five ISO 19650-4 acceptance criteria:
  1. Conformity  — ISO 19650-2 container naming, status, and suitability alignment
  2. Continuity  — unbroken revision lineage across handovers / CDE migrations
  3. Consistency — zero open metadata discrepancies on the deliverable
  4. Completeness — expected deliverable present and meets milestone/status threshold
  5. Communication — open BCF blockers and review turnaround readiness
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Callable

import yaml

from cde_json.adapters.tabular import read_csv_rows
from cde_json.contract import card_check
from cde_json.controlling import STATUS_RANK, _norm_phase, required_status
from cde_json.models import ContainerRecord, ProjectSpine

_STATUS_RANK_CI = {k.lower(): v for k, v in STATUS_RANK.items()}


def _status_rank(raw: str, default: int) -> int:
    return _STATUS_RANK_CI.get(str(raw or "").strip().lower(), default)


def load_midp_schedule(path: str | Path) -> list[dict[str, Any]]:
    """Load expected MIDP/TIDP deliverables from a `.yaml`/`.yml` or `.csv` file."""
    items = _read_schedule(Path(path))
    for idx, item in enumerate(items, start=1):
        name = item.get("deliverable_id") or item.get("container_id") or f"item {idx}"
        item["required_status"] = required_status(item.get("required_status") or "Shared", f"MIDP/TIDP schedule {Path(path).name}, {name}")
    return items


def _read_schedule(p: Path) -> list[dict[str, Any]]:
    if not p.is_file():
        raise FileNotFoundError(f"MIDP/TIDP schedule file not found: {p}")

    if p.suffix.lower() in (".yaml", ".yml"):
        try:
            raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise ValueError(f"MIDP/TIDP schedule {p.name} is not valid YAML: {exc}") from exc
        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, dict):
            items = raw.get("deliverables") or raw.get("items") or raw.get("midp") or []
        else:
            items = []
        if not isinstance(items, list):
            raise ValueError(f"MIDP/TIDP schedule {p.name}: 'deliverables' must be a list of items")
        out = [dict(item) for item in items if isinstance(item, dict)]
        if not out:
            # An empty schedule would otherwise score 100 % on every 5C criterion.
            raise ValueError(
                f"MIDP/TIDP schedule {p.name} has no deliverables "
                "(expected a list, or a 'deliverables:' list of items with deliverable_id/container_id)"
            )
        return out

    if p.suffix.lower() == ".csv":
        rows: list[dict[str, Any]] = []
        for row in read_csv_rows(p)[1]:
            norm = {k.lower().replace(" ", "_"): v for k, v in row.items() if k}
            if any(norm.values()):
                rows.append(norm)
        if not rows:
            raise ValueError(f"MIDP/TIDP schedule {p.name} has no deliverable rows (expected a header row and one row per item)")
        return rows

    raise ValueError(f"Unsupported MIDP/TIDP format: {p.suffix} (expected .yaml, .yml, or .csv)")


def _match_container(item: dict[str, Any], containers: list[ContainerRecord]) -> ContainerRecord | None:
    expected_cid = str(item.get("container_id") or "").strip().upper()
    if expected_cid:
        for c in containers:
            if c.container_id.strip().upper() == expected_cid:
                return c
            if any(m.strip().upper() == expected_cid for m in c.migrated_from_ids):
                return c
        return None

    # Without a container_id, match on criteria; task_team stands in for discipline when that is missing.
    exp_disc = str(item.get("discipline") or item.get("task_team") or "").strip().upper()
    exp_type = str(item.get("document_type") or "").strip().lower()
    exp_level = str(item.get("level") or "").strip().upper()
    if not (exp_disc or exp_type or exp_level):
        return None  # no criteria: never fall back to the first container
    for c in containers:
        if exp_disc and c.discipline.strip().upper() != exp_disc:
            continue
        if exp_type and c.document_type.strip().lower() != exp_type:
            continue
        if exp_level and c.level.strip().upper() != exp_level:
            continue
        return c
    return None


def evaluate_midp_5c(spine: ProjectSpine, schedule: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate expected MIDP/TIDP items against the ProjectSpine using ISO 19650-4 5C criteria."""
    open_bcf_by_cid: dict[str, int] = {}
    for bcf in spine.bcf_issues:
        if bcf.status.lower() not in ("closed", "resolved", "done"):
            for cid in bcf.linked_container_ids:
                k = cid.strip().upper()
                open_bcf_by_cid[k] = open_bcf_by_cid.get(k, 0) + 1

    results: list[dict[str, Any]] = []
    c_totals = {"conformity": 0, "continuity": 0, "consistency": 0, "completeness": 0, "communication": 0}

    for idx, item in enumerate(schedule, start=1):
        deliverable_id = str(item.get("deliverable_id") or item.get("container_id") or f"MIDP-{idx:03d}")
        req_status = str(item.get("required_status") or "Shared").strip()
        req_suit = str(item.get("required_suitability") or "").strip().upper()
        req_phase = _norm_phase(str(item.get("milestone") or item.get("phase") or ""))
        req_rank = _status_rank(req_status, 2)

        matched = _match_container(item, spine.containers)
        if matched is None:
            checks = {
                "conformity": False,
                "continuity": False,
                "consistency": False,
                "completeness": False,
                "communication": False,
            }
            notes = ["Expected deliverable missing from CDE register/folder."]
            results.append({
                "deliverable_id": deliverable_id,
                "task_team": str(item.get("task_team") or item.get("discipline") or "UNASSIGNED"),
                "milestone": str(item.get("milestone") or item.get("phase") or ""),
                "loin_level": str(item.get("loin_level") or ""),
                "ids_spec": str(item.get("ids_spec") or ""),
                "required_status": req_status,
                "matched_container_id": None,
                "actual_status": "MISSING",
                "actual_suitability": "",
                "checks_5c": checks,
                "overall_pass": False,
                "notes": notes,
            })
            continue

        notes: list[str] = []
        # 1. Conformity: ISO 19650 7-field ID + suitability match (when required)
        iso_ok = card_check.parse_iso19650(matched.container_id) is not None
        suit_ok = (not req_suit) or (matched.current_suitability.strip().upper() == req_suit)
        conformity = iso_ok and suit_ok
        if not iso_ok:
            notes.append(f"Non-7-field ISO 19650 container ID: {matched.container_id}")
        if not suit_ok:
            notes.append(f"Suitability {matched.current_suitability or 'none'} != required {req_suit}")

        # 2. Continuity: at least one revision and no unknown/empty revision IDs
        continuity = len(matched.revisions) >= 1 and all(bool(r.revision_id.strip()) for r in matched.revisions)
        if not continuity:
            notes.append("Incomplete revision lineage.")

        # 3. Consistency: zero open discrepancies on container
        open_disc = [d for d in matched.discrepancies if d.resolution_status == "open"]
        consistency = len(open_disc) == 0
        if not consistency:
            notes.append(f"{len(open_disc)} open metadata discrepancy flag(s).")

        # 4. Completeness: status rank meets required status (and phase matches if required)
        act_rank = _status_rank(matched.current_status, 0)
        phase_ok = (not req_phase) or (_norm_phase(matched.current_phase) == req_phase) or (not matched.current_phase)
        completeness = (act_rank >= req_rank) and (matched.current_status.strip().lower() != "archived") and phase_ok
        if act_rank < req_rank or matched.current_status.strip().lower() == "archived":
            notes.append(f"Status {matched.current_status} below required {req_status}.")
        if not phase_ok:
            notes.append(f"Phase {matched.current_phase} != milestone {req_phase}.")

        # 5. Communication: zero open BCF blockers on this container
        bcf_open = open_bcf_by_cid.get(matched.container_id.strip().upper(), 0)
        communication = bcf_open == 0
        if not communication:
            notes.append(f"{bcf_open} open BCF issue(s) blocking deliverable.")

        checks = {
            "conformity": conformity,
            "continuity": continuity,
            "consistency": consistency,
            "completeness": completeness,
            "communication": communication,
        }
        for k, v in checks.items():
            if v:
                c_totals[k] += 1

        results.append({
            "deliverable_id": deliverable_id,
            "task_team": str(item.get("task_team") or item.get("discipline") or matched.discipline or "UNASSIGNED"),
            "milestone": str(item.get("milestone") or item.get("phase") or ""),
            "loin_level": str(item.get("loin_level") or ""),
            "ids_spec": str(item.get("ids_spec") or ""),
            "required_status": req_status,
            "matched_container_id": matched.container_id,
            "actual_status": matched.current_status,
            "actual_suitability": matched.current_suitability,
            "checks_5c": checks,
            "overall_pass": all(checks.values()),
            "notes": notes,
        })

    total = len(results)
    passed = sum(1 for r in results if r["overall_pass"])
    # No expected deliverables -> no score (None), never 100 %.
    rates = {k: round((c_totals[k] / total) * 100.0, 1) if total else None for k in c_totals}
    return {
        "schema": "cde.midp_5c/1",
        "project_id": spine.project_id,
        "generated_at": spine.generated_at,
        "summary": {
            "total_expected": total,
            "overall_pass_count": passed,
            "overall_pass_pct": round((passed / total) * 100.0, 1) if total else None,
            "rates_5c_pct": rates,
        },
        "deliverables": results,
    }


def write_midp_5c_report(
    spine: ProjectSpine,
    out_dir: str | Path,
    midp_path: str | Path,
    *,
    scrub: Callable[[Any], Any] | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Evaluate MIDP/TIDP 5C criteria and write `monitoring/midp_5c_report.{json,md}`.

    `scrub` is the function of `--anonymize`; with it, a task team that is not a discipline code is left out.
    """
    schedule = load_midp_schedule(midp_path)
    report = evaluate_midp_5c(spine, schedule)
    if scrub:
        report = scrub(report)
        for item in report["deliverables"]:
            if not re.fullmatch(r"[A-Z]{1,4}|UNASSIGNED|(?:ORG|ACTOR|DISC)_[0-9a-f]{8}", item["task_team"]):
                item["task_team"] = "(anonymized)"

    mon = Path(out_dir) / "monitoring"
    mon.mkdir(parents=True, exist_ok=True)
    p_json = mon / "midp_5c_report.json"
    p_md = mon / "midp_5c_report.md"

    p_json.write_text(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")

    s = report["summary"]
    r5 = {k: ("n/a" if v is None else f"{v}%") for k, v in s["rates_5c_pct"].items()}
    pass_pct = "n/a" if s["overall_pass_pct"] is None else f"{s['overall_pass_pct']}%"
    lines = [
        f"# ISO 19650-4 5C MIDP/TIDP Delivery Report — `{spine.project_id}`",
        "",
        f"- **Expected Deliverables:** {s['total_expected']} | **Full 5C Pass:** {s['overall_pass_count']} ({pass_pct})",
        f"- **5C Scores:** Conformity {r5['conformity']} | Continuity {r5['continuity']} | Consistency {r5['consistency']} | Completeness {r5['completeness']} | Communication {r5['communication']}",
        "",
        "| Deliverable | Task Team | Milestone | Matched Container | Status | Conf | Cont | Cons | Comp | Comm | Notes |",
        "| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for d in report["deliverables"]:
        c = d["checks_5c"]
        yn = lambda b: "PASS" if b else "FAIL"
        notes_str = "; ".join(d["notes"]).replace("|", "\\|") or "—"
        lines.append(
            f"| `{d['deliverable_id']}` | {d['task_team']} | {d['milestone'] or '—'} | `{d['matched_container_id'] or 'MISSING'}` "
            f"| `{d['actual_status']}` | {yn(c['conformity'])} | {yn(c['continuity'])} | {yn(c['consistency'])} "
            f"| {yn(c['completeness'])} | {yn(c['communication'])} | {notes_str} |"
        )
    lines.append("")
    p_md.write_text("\n".join(lines), encoding="utf-8")

    return report, {"midp_5c_json": str(p_json), "midp_5c_md": str(p_md)}
