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
from cde_json.anonymize import anonymize_with_scrubber, refuse_mixed_output
from cde_json.card_writer import write_cde_card
from cde_json.context import apply_registry_context
from cde_json.contract import card_check
from cde_json.controlling import load_phase_template, write_monitoring_reports
from cde_json.federate import federate_workspace
from cde_json.graph import write_library_graph, write_stakeholder_matrix
from cde_json.ledger import write_history_ledger
from cde_json.midp import load_midp_schedule, write_midp_5c_report
from cde_json.models import ProjectSpine, RevisionRecord, safe_slug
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
    phase_template: str = "iso19650_gates",
    emit_jsonld: bool = False,
    anonymize: bool = False,
    anon_salt: str | None = None,
    generated_at: str | None = None,
    midp_path: str | None = None,
    context_path: str | None = None,
) -> dict[str, Any]:
    """Run the full conversion, reconciliation, sibling federation, controlling, and rendering."""
    tpl = load_phase_template(phase_template)
    run_ts = card_check.resolve_generated_at(generated_at)
    spine = ProjectSpine(
        project_id=project_id,
        project_name=project_name,
        lifecycle_framework=str(tpl.get("framework", "ISO_19650")),
        generated_at=run_ts,
    )

    all_revisions: list[RevisionRecord] = []
    input_records: list[dict[str, Any]] = []

    def _record_file(path_like: str | Path, role: str, profile: str | None = None) -> None:
        p = Path(path_like)
        if p.is_file():
            rec: dict[str, Any] = {
                "filename": p.name,
                "sha256": card_check.sha256_file(p),
                "role": role,
            }
            if profile:
                rec["profile"] = profile
            input_records.append(rec)

    for reg_path, profile in (registers or []):
        # a card names no folders of this computer: of your own profile, only the file name
        _record_file(reg_path, "register", profile=Path(profile).name if Path(profile).is_file() else profile)
        src, revs, warns = ingest_tabular_register(reg_path, profile_name=profile, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.warnings.extend(warns)

    for folder in (folders or []):
        if not Path(folder).is_dir():
            raise FileNotFoundError(f"folder not found: {folder}")
        src, revs, warns = ingest_iso19650_folder(folder, observed_at=run_ts, fixed_mtime=generated_at, out_dir=out_dir)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.warnings.extend(warns)
        for r in revs:
            if r.sha256 and r.filename:
                input_records.append({"filename": Path(r.filename).name, "sha256": r.sha256, "role": "folder_item"})

    for oc_path in (opencde_files or []):
        _record_file(oc_path, "opencde")
        src, revs, issues, warns = ingest_opencde_snapshot(oc_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.bcf_issues.extend(issues)
        spine.warnings.extend(warns)

    for bcf_path in (bcf_files or []):
        _record_file(bcf_path, "bcf")
        src, issues, warns = ingest_bcf_xml(bcf_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        spine.bcf_issues.extend(issues)
        spine.warnings.extend(warns)

    for icdd_path in (icdd_files or []):
        _record_file(icdd_path, "icdd")
        src, revs, links, warns = ingest_icdd_archive(icdd_path, observed_at=run_ts)
        spine.cde_sources.append(src)
        all_revisions.extend(revs)
        spine.semantic_links.extend(links)
        spine.warnings.extend(warns)

    explicit_map = load_id_mapping(id_map_path)
    safe_slug(project_id)
    if link_workspace and not Path(link_workspace).is_dir():
        raise FileNotFoundError(f"--link-workspace folder not found: {Path(link_workspace).name}")
    if midp_path:
        load_midp_schedule(midp_path)
    reconcile_revisions(spine, all_revisions, explicit_id_map=explicit_map)

    federation_stats: dict[str, int] = {}
    if link_workspace:
        federation_stats = federate_workspace(spine, link_workspace)

    # No public fallback salt: name hashes are only written with the user's own key.
    salt = anon_salt if anon_salt and anon_salt.strip() else ""
    scrub = None
    if anonymize:
        refuse_mixed_output(out_dir)
        scrub = anonymize_with_scrubber(spine, salt=salt)
        for rec in input_records:
            rec["filename"] = scrub(rec["filename"])
    if not salt:
        spine.warnings.append("no --anon-salt given: actor hashes omitted")

    # Read all remaining inputs before the first write, so bad input never leaves half an output folder.
    context_info: dict[str, Any] = {}
    if context_path:
        context_info = apply_registry_context(spine, context_path, input_records=input_records)
        spine.warnings.extend(context_info.get("warnings") or [])
        if scrub:
            for part in ("context_fills", "cross_checks", "context_claims_by_ref"):
                context_info[part] = scrub(context_info.get(part))

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    ledger_info = write_history_ledger(spine, out_path / "_history")
    graph_info = write_library_graph(spine, out_path)
    stakeholder_csv = write_stakeholder_matrix(spine, out_path)
    kpis, controlling = write_monitoring_reports(spine, out_path, template_ref=phase_template)
    output_files = write_all_core_outputs(
        spine,
        out_path,
        kpis,
        controlling,
        emit_jsonld=emit_jsonld,
        context_fills=context_info.get("context_fills"),
        cross_checks=context_info.get("cross_checks"),
    )

    midp_summary: dict[str, Any] = {}
    if midp_path:
        midp_report, midp_files = write_midp_5c_report(spine, out_path, midp_path, scrub=scrub)
        output_files.update(midp_files)
        midp_summary = midp_report["summary"]

    card_path = write_cde_card(
        spine,
        out_path,
        cde_json_path=Path(output_files["cde_json"]),
        manifest_path=Path(output_files["manifest"]),
        input_records=input_records,
        generated_at=run_ts,
        provenance_salt=salt,
        context_meta=context_info.get("context_meta"),
        context_claims_by_ref=context_info.get("context_claims_by_ref"),
    )
    output_files["card_json"] = str(card_path)

    return {
        "project_id": spine.project_id,
        "out_dir": str(out_path),
        "kpis": kpis,
        "controlling": controlling,
        "midp_5c": midp_summary,
        "federation": federation_stats,
        "ledger": ledger_info,
        "graph": graph_info,
        "stakeholder_matrix": str(stakeholder_csv),
        "files": output_files,
    }
