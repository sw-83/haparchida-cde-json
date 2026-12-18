# SPDX-License-Identifier: Apache-2.0
"""Declarative ISO 19650 / HOAI / DBL Delivery Controlling & Bottleneck KPIs."""

from __future__ import annotations

from collections import defaultdict
import csv
from datetime import datetime
import json
from pathlib import Path
from typing import Any

import yaml

from cde_json.models import ContainerRecord, ProjectSpine
from cde_json.normalize import normalize_iso19650_status
from cde_json.reconcile import _is_rejection_outcome

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATUS_RANK = {"Unknown": 0, "WIP": 1, "Shared": 2, "Published": 3, "Archived": -1}
DEFAULT_PHASE_TEMPLATE = "iso19650_gates"


def list_builtin_phase_templates() -> list[str]:
    """Return sorted IDs of all built-in phase-gate templates."""
    if not TEMPLATES_DIR.is_dir():
        return []
    return sorted(p.stem for p in TEMPLATES_DIR.glob("*.yaml"))


def _norm_phase(phase: str | None) -> str:
    """Normalize European phase labels ('LPH 5'/'LP 5'/'LP5' -> 'LP5', 'RIBA Stage 4'/'Stage 4' -> 'STAGE 4', 'SIA 32'/'Phase 32' -> '32')."""
    text = (phase or "").strip()
    if not text:
        return ""
    compact = " ".join(text.upper().split())
    if compact.startswith("LPH"):
        rest = compact[3:].strip()
        if rest:
            return f"LP{rest}"
    if compact.startswith("LP "):
        rest = compact[3:].strip()
        if rest:
            return f"LP{rest}"
    if compact.startswith("RIBA "):
        compact = compact[5:].strip()
    if compact.startswith("SIA "):
        rest = compact[4:].strip()
        if rest:
            return rest
    if compact.startswith("PHASE "):
        rest = compact[6:].strip()
        if rest:
            return rest
    return compact


def required_status(raw: Any, where: str) -> str:
    """WIP, Shared or Published, also from words such as "freigegeben". A typing error must not lower or raise the bar."""
    state = normalize_iso19650_status(str(raw))[0]
    if STATUS_RANK[state] < 1:
        raise ValueError(f"{where}: required_status '{raw}' is not known. Use WIP, Shared or Published.")
    return state


def load_phase_template(template_ref: str = DEFAULT_PHASE_TEMPLATE) -> dict[str, Any]:
    candidate = Path(template_ref)
    if candidate.is_file():
        tpl = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
        for gate in tpl.get("gates") or []:
            gate["required_status"] = required_status(gate.get("required_status") or "Published", f"{candidate.name}, gate {gate.get('gate_id', '?')}")
        return tpl
    builtin = TEMPLATES_DIR / f"{template_ref}.yaml"
    if builtin.is_file():
        return yaml.safe_load(builtin.read_text(encoding="utf-8")) or {}
    raise FileNotFoundError(f"Unknown phase-gate template: {template_ref}")


def _parse_iso(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def compute_kpis(spine: ProjectSpine) -> dict[str, Any]:
    """Compute approval turnaround times, rejection churn, revision velocity, and BCF blockers per discipline."""
    by_disc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "discipline": "",
            "container_count": 0,
            "revision_count": 0,
            "published_count": 0,
            "wip_count": 0,
            "shared_count": 0,
            "rejection_count": 0,
            "turnaround_days": [],
            "open_bcf_count": 0,
        }
    )

    # one BCF topic can arrive from several sources (BCF file, openCDE snapshot): count each topic GUID once
    open_topics_by_container: dict[str, set[str]] = defaultdict(set)
    for bcf in spine.bcf_issues:
        if bcf.status.lower() not in ("closed", "resolved", "done"):
            for cid in bcf.linked_container_ids:
                open_topics_by_container[cid].add(bcf.topic_guid)
    open_bcf_by_container = {cid: len(guids) for cid, guids in open_topics_by_container.items()}

    for c in spine.containers:
        disc = c.discipline or "UNASSIGNED"
        row = by_disc[disc]
        row["discipline"] = disc
        row["container_count"] += 1
        row["revision_count"] += len(c.revisions)
        if c.current_status == "Published":
            row["published_count"] += 1
        elif c.current_status == "WIP":
            row["wip_count"] += 1
        elif c.current_status == "Shared":
            row["shared_count"] += 1
        row["open_bcf_count"] += open_bcf_by_container.get(c.container_id, 0)

        for r in c.revisions:
            if _is_rejection_outcome(r.review_outcome):
                row["rejection_count"] += 1
            t_up = _parse_iso(r.uploaded_at)
            t_done = _parse_iso(r.approved_at or r.reviewed_at)
            if t_up and t_done and t_done >= t_up:
                row["turnaround_days"].append((t_done - t_up).total_seconds() / 86400.0)

    disc_rows: list[dict[str, Any]] = []
    for disc in sorted(by_disc.keys()):
        r = by_disc[disc]
        days = r["turnaround_days"]
        avg_days = round(sum(days) / len(days), 2) if days else None
        churn_pct = round(100.0 * r["rejection_count"] / max(1, r["revision_count"]), 1)
        disc_rows.append(
            {
                "discipline": disc,
                "container_count": r["container_count"],
                "revision_count": r["revision_count"],
                "published_count": r["published_count"],
                "shared_count": r["shared_count"],
                "wip_count": r["wip_count"],
                "rejection_count": r["rejection_count"],
                "rejection_churn_pct": churn_pct,
                "avg_review_days": avg_days if avg_days is not None else "",
                "open_bcf_blockers": r["open_bcf_count"],
            }
        )

    total_c = len(spine.containers)
    pub_c = sum(1 for c in spine.containers if c.current_status == "Published")
    open_bcf = len({b.topic_guid for b in spine.bcf_issues if b.status.lower() not in ("closed", "resolved", "done")})
    return {
        "total_containers": total_c,
        "total_revisions": sum(len(c.revisions) for c in spine.containers),
        "published_pct": round(100.0 * pub_c / max(1, total_c), 1),
        "open_bcf_issues": open_bcf,
        "total_bcf_issues": len({b.topic_guid for b in spine.bcf_issues}),
        "discrepancy_count": len(spine.discrepancies),
        "correction_count": sum(len(c.corrections) for c in spine.containers),
        "by_discipline": disc_rows,
    }


def _container_rank_in_phase(c: ContainerRecord, phase: str) -> int | None:
    """Return max active ISO 19650 status rank achieved by container in `phase` (preserving historical phase gates).

    A container withdrawn in this phase has no rank left; one withdrawn in a later phase keeps what it reached here.
    """
    if not phase:
        return STATUS_RANK.get(c.current_status, 0)
    target = _norm_phase(phase)
    if c.current_status == "Archived" and _norm_phase(c.current_phase) == target:
        return STATUS_RANK["Archived"]
    phase_revs = [r for r in c.revisions if _norm_phase(r.phase) == target]
    if phase_revs:
        return max(STATUS_RANK.get(r.status, 0) for r in phase_revs)
    if _norm_phase(c.current_phase) == target:
        return STATUS_RANK.get(c.current_status, 0)
    return None


def evaluate_delivery_controlling(spine: ProjectSpine, template_ref: str = DEFAULT_PHASE_TEMPLATE) -> dict[str, Any]:
    """Evaluate containers against declarative ISO 19650 / HOAI / DBL phase-gate requirements."""
    tpl = load_phase_template(template_ref)
    gates_out: list[dict[str, Any]] = []

    for gate in tpl.get("gates") or []:
        phase = str(gate.get("phase", ""))
        req_status = str(gate.get("required_status", "Published"))
        req_rank = STATUS_RANK.get(req_status, 3)
        req_discs = [str(d) for d in gate.get("required_disciplines", [])]

        disc_status: list[dict[str, Any]] = []
        passed_discs = 0

        for disc in req_discs:
            matching_ranks = [
                rank
                for c in spine.containers
                if c.discipline == disc
                for rank in (_container_rank_in_phase(c, phase),)
                if rank is not None
            ]
            ready_count = sum(1 for rnk in matching_ranks if rnk >= req_rank)
            if matching_ranks and ready_count == len(matching_ranks):
                state = "PASS"
                passed_discs += 1
            elif ready_count > 0:
                state = "WARN_PARTIAL"
            elif matching_ranks:
                state = "WARN_INCOMPLETE_STATUS"
            else:
                state = "MISSING"
            disc_status.append(
                {
                    "discipline": disc,
                    "state": state,
                    "matching_containers": len(matching_ranks),
                    "ready_containers": ready_count,
                }
            )

        completeness = round(100.0 * passed_discs / max(1, len(req_discs)), 1)
        gates_out.append(
            {
                "gate_id": gate.get("gate_id", ""),
                "phase": phase,
                "label": gate.get("label", phase),
                "required_status": req_status,
                "completeness_pct": completeness,
                "disciplines": disc_status,
            }
        )

    return {
        "template_id": tpl.get("template_id", template_ref),
        "framework": tpl.get("framework", "ISO_19650"),
        "gates": gates_out,
    }


def write_monitoring_reports(
    spine: ProjectSpine,
    out_dir: str | Path,
    template_ref: str = DEFAULT_PHASE_TEMPLATE,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Write monitoring/bottlenecks_and_kpis.csv and monitoring/delivery_controlling.md."""
    mon_dir = Path(out_dir) / "monitoring"
    mon_dir.mkdir(parents=True, exist_ok=True)

    kpis = compute_kpis(spine)
    controlling = evaluate_delivery_controlling(spine, template_ref)

    csv_path = mon_dir / "bottlenecks_and_kpis.csv"
    fieldnames = [
        "discipline",
        "container_count",
        "revision_count",
        "published_count",
        "shared_count",
        "wip_count",
        "rejection_count",
        "rejection_churn_pct",
        "avg_review_days",
        "open_bcf_blockers",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for row in kpis["by_discipline"]:
            w.writerow(row)

    md_lines = [
        "---",
        f"project_id: {json.dumps(spine.project_id, ensure_ascii=False)}",
        f"template_id: {json.dumps(str(controlling['template_id']), ensure_ascii=False)}",
        f"framework: {json.dumps(str(controlling['framework']), ensure_ascii=False)}",
        "---",
        "",
        f"# Delivery Controlling Report — `{spine.project_id}` ({controlling['framework']})",
        "",
        "> Grounded in DIN EN ISO 19650-1/4, Klusmann et al. (2020, `10.22260/ISARC2020/0032`), and Akbas et al. (2025, `10.36680/j.itcon.2025.030`).",
        "",
    ]
    for g in controlling["gates"]:
        md_lines.append(f"## {g['label']} (`{g['gate_id']}` — {g['completeness_pct']}%)")
        md_lines.append(f"- **Required ISO 19650 State:** `{g['required_status']}`")
        md_lines.append("")
        md_lines.append("| Discipline | Gate Status | Matching Containers | Ready Containers |")
        md_lines.append("| :--- | :--- | ---: | ---: |")
        for d in g["disciplines"]:
            md_lines.append(f"| `{d['discipline']}` | **{d['state']}** | {d['matching_containers']} | {d['ready_containers']} |")
        md_lines.append("")

    (mon_dir / "delivery_controlling.md").write_text("\n".join(md_lines), encoding="utf-8")
    return kpis, controlling
