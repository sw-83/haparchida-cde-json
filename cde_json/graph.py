# SPDX-License-Identifier: Apache-2.0
"""Zero-DB plain-file semantic knowledge graph (_library/{catalog.jsonl,nodes.csv,edges.csv}) & stakeholder matrix."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from cde_json.models import ProjectSpine


def bcf_record_id(cde_source_id: str, topic_guid: str) -> str:
    """Graph node id of one BCF issue record: `<cde_source_id>:<topic_guid>`."""
    return f"{cde_source_id or 'unknown_source'}:{topic_guid}"


def write_library_graph(spine: ProjectSpine, out_dir: str | Path) -> dict[str, Any]:
    """Emit _library/catalog.jsonl, _library/nodes.csv, and _library/edges.csv."""
    lib_dir = Path(out_dir) / "_library"
    lib_dir.mkdir(parents=True, exist_ok=True)

    nodes: dict[str, dict[str, str]] = {}
    edges: list[dict[str, str]] = []
    seen_edges: set[tuple[str, str, str]] = set()

    def add_node(node_id: str, node_type: str, label: str, extra: str = "") -> None:
        if node_id and node_id not in nodes:
            nodes[node_id] = {"node_id": node_id, "node_type": node_type, "label": label, "metadata": extra}

    def add_edge(src: str, dst: str, rel: str, prov: str = "", reason: str = "") -> None:
        key = (src, dst, rel)
        if src and dst and key not in seen_edges:
            seen_edges.add(key)
            edges.append({"source": src, "target": dst, "relation": rel, "provenance": prov, "reason": reason})

    add_node(spine.project_id, "Project", spine.project_name, spine.lifecycle_framework)

    for src in spine.cde_sources:
        add_node(src.cde_source_id, "CdePlatform", src.vendor_profile or src.adapter, src.adapter)
        add_edge(spine.project_id, src.cde_source_id, "USES_CDE", src.adapter, "Ingested CDE source")

    for org in spine.stakeholders:
        add_node(org.org_id, "StakeholderOrg", org.name, org.discipline)
        add_edge(spine.project_id, org.org_id, "INVOLVES_STAKEHOLDER", "reconcile", ",".join(org.roles))

    org_by_name = {o.name: o.org_id for o in spine.stakeholders}

    catalog_lines: list[str] = []
    for c in spine.containers:
        add_node(c.container_id, "Container", c.title or c.container_id, f"{c.discipline}|{c.current_status}|{c.current_phase}")
        add_edge(spine.project_id, c.container_id, "HAS_CONTAINER", ",".join(c.cde_sources))
        if c.current_phase:
            phase_id = f"PHASE:{c.current_phase}"
            add_node(phase_id, "LifecyclePhase", c.current_phase)
            add_edge(c.container_id, phase_id, "IN_PHASE", "iso19650")

        for rev in c.revisions:
            rev_node = f"{c.container_id}@{rev.revision_id}"
            add_node(rev_node, "Revision", f"{c.container_id} ({rev.revision_id})", f"{rev.status}|{rev.suitability}")
            add_edge(c.container_id, rev_node, "HAS_REVISION", rev.cde_source_id)
            if rev.uploaded_by and rev.uploaded_by in org_by_name:
                add_edge(rev_node, org_by_name[rev.uploaded_by], "AUTHORED_BY", rev.cde_source_id)
            if rev.reviewed_by and rev.reviewed_by in org_by_name:
                add_edge(rev_node, org_by_name[rev.reviewed_by], "REVIEWED_BY", rev.cde_source_id)
            if rev.approved_by and rev.approved_by in org_by_name:
                add_edge(rev_node, org_by_name[rev.approved_by], "APPROVED_BY", rev.cde_source_id)

        catalog_lines.append(
            json.dumps(
                {
                    "project_id": spine.project_id,
                    "container_id": c.container_id,
                    "title": c.title,
                    "discipline": c.discipline,
                    "document_type": c.document_type,
                    "level": c.level,
                    "current_phase": c.current_phase,
                    "current_status": c.current_status,
                    "current_suitability": c.current_suitability,
                    "current_revision": c.current_revision,
                    "sha256": c.current_sha256,
                    "cde_sources": c.cde_sources,
                    "linked_haparchida_artifacts": c.linked_haparchida_artifacts,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )

    # One node per issue record (`<cde_source_id>:<topic_guid>`), so it stays clear which source reported
    # what. Records of the same BCF topic are joined by SAME_TOPIC edges; they are not merged.
    records_by_topic: dict[str, list[str]] = {}
    for issue in spine.bcf_issues:
        rec_id = bcf_record_id(issue.cde_source_id, issue.topic_guid)
        add_node(rec_id, "BcfIssue", issue.title,
                 f"{issue.status}|{issue.priority}|source={issue.cde_source_id}|topic={issue.topic_guid}")
        if issue.cde_source_id:
            add_edge(rec_id, issue.cde_source_id, "REPORTED_IN", issue.source_adapter, "BCF issue record source")
        for cid in issue.linked_container_ids:
            add_edge(rec_id, cid, "TRACKS_ISSUE", issue.cde_source_id, "BCF document reference")
        for ifc_guid in issue.affected_ifc_guids:
            add_node(ifc_guid, "IfcElement", ifc_guid)
            add_edge(rec_id, ifc_guid, "AFFECTS_IFC_ELEMENT", issue.cde_source_id, "BCF viewpoint component selection")
        records_by_topic.setdefault(issue.topic_guid, [])
        if rec_id not in records_by_topic[issue.topic_guid]:
            records_by_topic[issue.topic_guid].append(rec_id)
    for topic, rec_ids in sorted(records_by_topic.items()):
        ordered = sorted(rec_ids)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                add_edge(a, b, "SAME_TOPIC", "bcf_topic_guid", f"Same BCF topic {topic}, reported by two sources")

    for link in spine.semantic_links:
        if link.source_type == "BcfIssue":
            continue  # written above, per issue record
        add_node(link.source_id, link.source_type, link.source_id)
        add_node(link.target_id, link.target_type, link.target_id)
        add_edge(link.source_id, link.target_id, link.relation, link.provenance, link.reason)

    (lib_dir / "catalog.jsonl").write_text("\n".join(catalog_lines) + ("\n" if catalog_lines else ""), encoding="utf-8")

    with (lib_dir / "nodes.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["node_id", "node_type", "label", "metadata"])
        w.writeheader()
        for row in sorted(nodes.values(), key=lambda x: (x["node_type"], x["node_id"])):
            w.writerow(row)

    with (lib_dir / "edges.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["source", "target", "relation", "provenance", "reason"])
        w.writeheader()
        for row in sorted(edges, key=lambda x: (x["relation"], x["source"], x["target"])):
            w.writerow(row)

    return {"nodes": len(nodes), "edges": len(edges), "catalog_entries": len(catalog_lines)}


def write_stakeholder_matrix(spine: ProjectSpine, out_dir: str | Path) -> Path:
    """Emit monitoring/stakeholder_matrix.csv mapping data_provider / data_user per phase (Hwang, 2024)."""
    mon_dir = Path(out_dir) / "monitoring"
    mon_dir.mkdir(parents=True, exist_ok=True)
    csv_path = mon_dir / "stakeholder_matrix.csv"

    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["org_id", "stakeholder_name", "discipline", "phase", "lifecycle_roles"])
        w.writeheader()
        for org in spine.stakeholders:
            if not org.lifecycle_roles:
                w.writerow(
                    {
                        "org_id": org.org_id,
                        "stakeholder_name": org.name,
                        "discipline": org.discipline,
                        "phase": "Unspecified",
                        "lifecycle_roles": "|".join(sorted(org.roles)),
                    }
                )
            else:
                for phase, roles in sorted(org.lifecycle_roles.items()):
                    w.writerow(
                        {
                            "org_id": org.org_id,
                            "stakeholder_name": org.name,
                            "discipline": org.discipline,
                            "phase": phase,
                            "lifecycle_roles": "|".join(sorted(roles)),
                        }
                    )
    return csv_path
