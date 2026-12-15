# SPDX-License-Identifier: Apache-2.0
"""Output renderers: 00_project_manifest.json, cde.json, dna.json, 00_Project_Overview.md, chunks.jsonl."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any

from cde_json import __version__
from cde_json.models import ProjectSpine, safe_slug


def build_manifest(spine: ProjectSpine, kpis: dict[str, Any], controlling: dict[str, Any]) -> dict[str, Any]:
    """Build runtime discovery manifest."""
    status_counts = Counter(c.current_status for c in spine.containers)
    disc_counts = Counter(c.discipline or "UNASSIGNED" for c in spine.containers)
    phase_counts = Counter(c.current_phase or "UNSPECIFIED" for c in spine.containers)
    unmapped_audit = [
        {
            "cde_source_id": s.cde_source_id,
            "vendor_profile": s.vendor_profile,
            "mapped_columns": s.mapped_columns,
            "unmapped_columns": s.unmapped_columns,
        }
        for s in spine.cde_sources
    ]
    return {
        "schema": "cde.manifest/1",
        "producer": {
            "tool": "haparchida-cde-json",
            "version": __version__,
            "schema": "cde.manifest/1",
            "generated_at": spine.generated_at,
        },
        "project_id": spine.project_id,
        "project_name": spine.project_name,
        "lifecycle_framework": spine.lifecycle_framework,
        "generated_at": spine.generated_at,
        "anonymized": spine.anonymized,
        "discovered_vocabulary": {
            "cde_sources": [s.cde_source_id for s in spine.cde_sources],
            "adapters": sorted({s.adapter for s in spine.cde_sources}),
            "disciplines": dict(sorted(disc_counts.items())),
            "iso19650_statuses": dict(sorted(status_counts.items())),
            "phases": dict(sorted(phase_counts.items())),
            "stakeholders": [s.name for s in spine.stakeholders],
        },
        "kpis_summary": {
            "total_containers": kpis["total_containers"],
            "total_revisions": kpis["total_revisions"],
            "published_pct": kpis["published_pct"],
            "open_bcf_issues": kpis["open_bcf_issues"],
            "discrepancy_count": kpis["discrepancy_count"],
            "sibling_correction_count": kpis["correction_count"],
        },
        "controlling_template": controlling["template_id"],
        "column_conservation_audit": unmapped_audit,
        "warnings": spine.warnings,
    }


def build_project_dna(spine: ProjectSpine, kpis: dict[str, Any]) -> dict[str, Any]:
    """Build compact Project & Building Construction DNA for DBL handover."""
    sibling_coverage: Counter[str] = Counter()
    for c in spine.containers:
        for conv, refs in c.linked_haparchida_artifacts.items():
            sibling_coverage[conv] += len(refs)
    return {
        "schema": "cde.project_dna/1",
        "project_id": spine.project_id,
        "project_name": spine.project_name,
        "lifecycle_framework": spine.lifecycle_framework,
        "cde_lineage": [
            {"cde_source_id": s.cde_source_id, "profile": s.vendor_profile, "phases": s.active_phases}
            for s in spine.cde_sources
        ],
        "stakeholder_count": len(spine.stakeholders),
        "container_count": kpis["total_containers"],
        "revision_count": kpis["total_revisions"],
        "published_pct": kpis["published_pct"],
        "open_bcf_issues": kpis["open_bcf_issues"],
        "sibling_haparchida_links": dict(sorted(sibling_coverage.items())),
        "handover_readiness_flags": {
            "discrepancies_open": kpis["discrepancy_count"],
            "metadata_corrections_applied": kpis["correction_count"],
            "multi_cde_migrations": sum(1 for c in spine.containers if c.migrated_from_ids),
        },
    }


def build_rag_chunks(spine: ProjectSpine, kpis: dict[str, Any]) -> list[dict[str, Any]]:
    """Build hierarchical GraphRAG-friendly chunks."""
    chunks: list[dict[str, Any]] = [
        {
            "chunk_id": f"{spine.project_id}:manifest",
            "chunk_type": "project_manifest",
            "project_id": spine.project_id,
            "text": (
                f"Project {spine.project_id} ({spine.project_name}) spans {len(spine.cde_sources)} CDE sources, "
                f"{kpis['total_containers']} containers, {kpis['total_revisions']} revisions ({kpis['published_pct']}% Published), "
                f"{kpis['open_bcf_issues']} open BCF issues, {kpis['correction_count']} sibling metadata corrections, "
                f"and {kpis['discrepancy_count']} metadata discrepancies."
            ),
        }
    ]
    for row in kpis["by_discipline"]:
        chunks.append(
            {
                "chunk_id": f"{spine.project_id}:disc:{row['discipline']}",
                "chunk_type": "discipline_summary",
                "project_id": spine.project_id,
                "discipline": row["discipline"],
                "text": (
                    f"Discipline {row['discipline']}: {row['container_count']} containers, {row['revision_count']} revisions, "
                    f"{row['published_count']} Published, {row['rejection_count']} rejections ({row['rejection_churn_pct']}% churn), "
                    f"avg review days={row['avg_review_days'] or 'n/a'}, open BCF blockers={row['open_bcf_blockers']}."
                ),
            }
        )
    for c in spine.containers:
        revs_str = " -> ".join(f"{r.revision_id}[{r.status}/{r.cde_source_id}]" for r in c.revisions)
        chunks.append(
            {
                "chunk_id": f"{spine.project_id}:container:{c.container_id}",
                "chunk_type": "container_lineage",
                "project_id": spine.project_id,
                "container_id": c.container_id,
                "discipline": c.discipline,
                "phase": c.current_phase,
                "status": c.current_status,
                "text": (
                    f"Container {c.container_id} ({c.title}): discipline={c.discipline}, phase={c.current_phase}, "
                    f"current_status={c.current_status} ({c.current_suitability}), lineage={revs_str}. "
                    f"MigratedFrom={c.migrated_from_ids}; LinkedArtifacts={list(c.linked_haparchida_artifacts.keys())}; "
                    f"Discrepancies={len(c.discrepancies)}; Corrections={len(c.corrections)}."
                ),
            }
        )
    # One chunk per issue record: the same BCF topic from two sources stays two records, each naming its source.
    for b in spine.bcf_issues:
        source = b.cde_source_id or "unknown_source"
        chunks.append(
            {
                "chunk_id": f"{spine.project_id}:bcf:{source}:{b.topic_guid}",
                "chunk_type": "bcf_issue",
                "project_id": spine.project_id,
                "topic_guid": b.topic_guid,
                "cde_source_id": b.cde_source_id,
                "source_adapter": b.source_adapter,
                "text": (
                    f"BCF Issue {b.topic_guid} from source {source} ({b.source_adapter or 'unknown adapter'}) "
                    f"[{b.status}/{b.priority}] '{b.title}': {b.description} "
                    f"AssignedTo={b.assigned_to}; Containers={b.linked_container_ids}; IfcGuids={b.affected_ifc_guids}."
                ),
            }
        )
    return chunks


def _q(val: str) -> str:
    """JSON-encode string literal for 100% valid YAML 1.2 frontmatter."""
    return json.dumps(str(val), ensure_ascii=False)


def render_overview_markdown(
    spine: ProjectSpine,
    manifest: dict[str, Any],
    kpis: dict[str, Any],
    controlling: dict[str, Any],
) -> str:
    """Render Executive AI Briefing Markdown (`00_Project_Overview.md`) with JSON-safe YAML 1.2 frontmatter."""
    src_json = json.dumps([s.cde_source_id for s in spine.cde_sources], ensure_ascii=False)
    safe_proj = spine.project_id.replace('"', "'")
    lines = [
        "---",
        f"schema: {_q(spine.schema)}",
        f"project_id: {_q(spine.project_id)}",
        f"project_name: {_q(spine.project_name)}",
        f"lifecycle_framework: {_q(spine.lifecycle_framework)}",
        f"cde_sources: {src_json}",
        f"container_count: {kpis['total_containers']}",
        f"revision_count: {kpis['total_revisions']}",
        f"published_pct: {kpis['published_pct']}",
        f"open_bcf_issues: {kpis['open_bcf_issues']}",
        f"discrepancy_count: {kpis['discrepancy_count']}",
        f"sibling_correction_count: {kpis['correction_count']}",
        f"anonymized: {'true' if spine.anonymized else 'false'}",
        "---",
        "",
        f"# Project Spine: `{spine.project_id}` — {spine.project_name}",
        "",
        "## AI Quick-Read Briefing",
        f"- **CDE Sources Ingested ({len(spine.cde_sources)}):** " + ", ".join(f"`{s.cde_source_id}` ({s.vendor_profile or s.adapter})" for s in spine.cde_sources),
        f"- **Lifecycle Status:** **{kpis['total_containers']}** containers / **{kpis['total_revisions']}** revisions (**{kpis['published_pct']}%** `Published`); **{sum(1 for c in spine.containers if c.migrated_from_ids)}** cross-CDE migrations reconciled.",
        f"- **Coordination & Quality:** **{kpis['open_bcf_issues']}** open BCF issues (of {kpis['total_bcf_issues']}); **{kpis['correction_count']}** sibling `haparchida-*` metadata corrections applied; **{kpis['discrepancy_count']}** unresolved discrepancies flagged.",
        "",
        "## Lifecycle & CDE Lineage",
        "```mermaid",
        "flowchart LR",
    ]
    for idx, src in enumerate(spine.cde_sources):
        node_id = f"S{idx}"
        label = f"{src.cde_source_id} ({src.adapter}: {src.record_count})".replace('"', "'")
        lines.append(f'    {node_id}["{label}"] --> SPINE["{safe_proj} Canonical Spine"]')
    lines.append('    SPINE --> DBL["DBL Project DNA & Controlling"]')
    lines.extend(["```", "", "## Discipline KPIs & Bottlenecks", ""])
    lines.append("| Discipline | Containers | Revisions | Published | Rejections | Churn % | Avg Review (d) | Open BCF |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in kpis["by_discipline"]:
        lines.append(
            f"| `{r['discipline']}` | {r['container_count']} | {r['revision_count']} | {r['published_count']} | "
            f"{r['rejection_count']} | {r['rejection_churn_pct']}% | {r['avg_review_days'] or '—'} | {r['open_bcf_blockers']} |"
        )

    lines.extend(["", f"## Delivery Controlling Summary (`{controlling['template_id']}`)", ""])
    lines.append("| Gate | Phase | Required State | Completeness |")
    lines.append("| :--- | :--- | :--- | ---: |")
    for g in controlling["gates"]:
        lines.append(f"| `{g['gate_id']}` | {g['phase']} | `{g['required_status']}` | {g['completeness_pct']}% |")

    if spine.bcf_issues:
        lines.extend(["", "## BCF Issues by Source", ""])
        lines.append("One row per issue record. A topic reported by two sources appears twice, once per source.")
        lines.append("")
        lines.append("| Topic | Title | Status | Priority | Source | Adapter | Containers |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for b in sorted(spine.bcf_issues, key=lambda x: (x.topic_guid, x.cde_source_id)):
            title = str(b.title).replace("|", "\\|")
            cids = ", ".join(f"`{c}`" for c in b.linked_container_ids) or "—"
            lines.append(
                f"| `{b.topic_guid}` | {title} | {b.status} | {b.priority or '—'} | "
                f"`{b.cde_source_id or 'unknown'}` | {b.source_adapter or '—'} | {cids} |"
            )

    if spine.discrepancies:
        lines.extend(["", "## Flagged Metadata Discrepancies (Non-Silent Audit)", ""])
        lines.append("| Container | Type | CDE Value | Other Source Value | Source |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for d in spine.discrepancies:
            lines.append(f"| `{d.container_id}` | `{d.type}` | `{d.cde_value}` | `{d.other_value}` | `{d.other_source}` |")

    lines.extend(["", "## Unmapped / Not Normalized Vendor Columns, and Why", ""])
    lines.append("| CDE Source | Profile | Unmapped Columns Preserved in `unmapped_vendor_fields` |")
    lines.append("| :--- | :--- | :--- |")
    for item in manifest["column_conservation_audit"]:
        unm = ", ".join(f"`{c}`" for c in item["unmapped_columns"]) if item["unmapped_columns"] else "_None (100% mapped)_"
        lines.append(f"| `{item['cde_source_id']}` | `{item['vendor_profile']}` | {unm} |")

    lines.append("")
    return "\n".join(lines)


def write_all_core_outputs(
    spine: ProjectSpine,
    out_dir: str | Path,
    kpis: dict[str, Any],
    controlling: dict[str, Any],
    emit_jsonld: bool = False,
    context_fills: list[dict[str, Any]] | None = None,
    cross_checks: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    """Write 00_project_manifest.json, <slug>.cde.json, <slug>.dna.json, 00_Project_Overview.md, chunks.jsonl, and optional JSON-LD."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    slug = safe_slug(spine.project_id)  # no path separators or `..`: files stay inside out_dir

    manifest = build_manifest(spine, kpis, controlling)
    dna = build_project_dna(spine, kpis)
    chunks = build_rag_chunks(spine, kpis)
    overview_md = render_overview_markdown(spine, manifest, kpis, controlling)

    paths: dict[str, str] = {}
    p_manifest = root / "00_project_manifest.json"
    p_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    paths["manifest"] = str(p_manifest)

    p_cde = root / f"{slug}.cde.json"
    cde_payload = spine.to_dict()
    cde_payload["producer"] = {
        "tool": "haparchida-cde-json",
        "version": __version__,
        "schema": spine.schema,
        "generated_at": spine.generated_at,
    }
    if context_fills:
        cde_payload["context_fills"] = context_fills
    if cross_checks:
        cde_payload["cross_checks"] = cross_checks
    p_cde.write_text(json.dumps(cde_payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    paths["cde_json"] = str(p_cde)

    p_dna = root / f"{slug}.dna.json"
    p_dna.write_text(json.dumps(dna, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    paths["dna_json"] = str(p_dna)

    p_md = root / "00_Project_Overview.md"
    p_md.write_text(overview_md, encoding="utf-8")
    paths["overview_md"] = str(p_md)

    p_chunks = root / f"{slug}.chunks.jsonl"
    p_chunks.write_text(
        "\n".join(json.dumps(ch, ensure_ascii=False, sort_keys=True) for ch in chunks) + "\n",
        encoding="utf-8",
    )
    paths["chunks_jsonl"] = str(p_chunks)

    if emit_jsonld:
        from cde_json.exporters.jsonld_icdd import export_jsonld_icdd

        p_jsonld = root / f"{slug}.icdd.jsonld"
        p_jsonld.write_text(json.dumps(export_jsonld_icdd(spine), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        paths["jsonld_icdd"] = str(p_jsonld)

    return paths
