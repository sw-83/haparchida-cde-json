# SPDX-License-Identifier: Apache-2.0
"""End-to-end orchestration pipeline for haparchida-cde-json."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from cde_json.adapters.bcf_xml import ingest_bcf_xml
from cde_json.adapters.folder_iso19650 import ingest_iso19650_folder
from cde_json.adapters.icdd import ingest_icdd_archive
from cde_json.adapters.opencde_api import ingest_opencde_snapshot
from cde_json.adapters.tabular import ingest_tabular_register
from cde_json.anonymize import anonymize_spine
from cde_json.controlling import load_phase_template, write_monitoring_reports
from cde_json.federate import federate_workspace
from cde_json.graph import write_library_graph, write_stakeholder_matrix
from cde_json.ledger import write_history_ledger
from cde_json.models import ProjectSpine, RevisionRecord
from cde_json.normalize import utc_now_iso
from cde_json.reconcile import load_id_mapping, reconcile_revisions
from cde_json.render import write_all_core_outputs


def run_pipeline(
    *,
    project_id: str,
    project_name: str,
    out_dir: str | Path,
    registers: list[tuple[str, str]] | None = None,
    folders: list[str] | None = None,
    opencde_files: list[str] | None = None,
    bcf_files: list[str] | None = None,
    icdd_files: list[str] | None = None,
    id_map_path: str | None = None,
    link_workspace: str | None = None,
    phase_template: str = "hoai_lp1_lp9",
    emit_jsonld: bool = False,
    anonymize: bool = False,
    anon_salt: str = "haparchida-cde-default",
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Run full Phase 1-5 conversion, reconciliation, sibling federation, controlling, and rendering."""
    tpl = load_phase_template(phase_template)
    run_ts = generated_at or utc_now_iso()
    spine = ProjectSpine(
        project_id=project_id,
        project_name=project_name,
        lifecycle_framework=str(tpl.get("framework", "ISO_19650")),
        generated_at=run_ts,
    )

    all_revisions: list[RevisionRecord] = []

    for reg_path, profile in (registers or []):
        src, revs, warns = ingest_tabular_register(reg_path, profile_name=profile, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.warnings.extend(warns)

    for folder in (folders or []):
        src, revs, warns = ingest_iso19650_folder(folder, observed_at=run_ts, fixed_mtime=generated_at)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.warnings.extend(warns)

    for oc_path in (opencde_files or []):
        src, revs, issues, warns = ingest_opencde_snapshot(oc_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.bcf_issues.extend(issues)
        spine.warnings.extend(warns)

    for bcf_path in (bcf_files or []):
        src, issues, warns = ingest_bcf_xml(bcf_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        spine.bcf_issues.extend(issues)
        spine.warnings.extend(warns)

    for icdd_path in (icdd_files or []):
        src, revs, links, warns = ingest_icdd_archive(icdd_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.semantic_links.extend(links)
        spine.warnings.extend(warns)

    explicit_map = load_id_mapping(id_map_path)
    reconcile_revisions(spine, all_revisions, explicit_id_map=explicit_map)

    federation_stats: dict[str, int] = {}
    if link_workspace:
        federation_stats = federate_workspace(spine, link_workspace)

    if anonymize:
        anonymize_spine(spine, salt=anon_salt)

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    ledger_info = write_history_ledger(spine, out_path / "_history")
    graph_info = write_library_graph(spine, out_path)
    stakeholder_csv = write_stakeholder_matrix(spine, out_path)
    kpis, controlling = write_monitoring_reports(spine, out_path, template_ref=phase_template)
    output_files = write_all_core_outputs(spine, out_path, kpis, controlling, emit_jsonld=emit_jsonld)

    return {
        "project_id": spine.project_id,
        "out_dir": str(out_path),
        "kpis": kpis,
        "controlling": controlling,
        "federation": federation_stats,
        "ledger": ledger_info,
        "graph": graph_info,
        "stakeholder_matrix": str(stakeholder_csv),
        "files": output_files,
    }
