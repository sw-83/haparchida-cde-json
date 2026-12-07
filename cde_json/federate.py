# SPDX-License-Identifier: Apache-2.0
"""Independent cross-haparchida semantic federator and provenance-tracked metadata corrector (QOC-4).

Consumes plain-file JSON / JSONL / YAML-frontmatter outputs from:
- haparchida-ifc-json (`00_manifest.json`, `*.compact.json`)
- haparchida-vectorpdf-json (`*.json` with `schema: vectorpdf.drawing/*`)
- haparchida-pdf-markdown (`_library/catalog.jsonl` or `*.record.json`)
- haparchida-outlook-markdown (`*.md` with YAML frontmatter `thread` & `attachments`)

Never mutates sibling outputs; enriches missing CDE fields with MetadataCorrection provenance
and flags conflicts (e.g., Published vs. Vorabzug) in discrepancies[] without silent overwrites.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from cde_json.models import (
    ContainerRecord,
    DiscrepancyFlag,
    LifecycleEvent,
    MetadataCorrection,
    ProjectSpine,
    SemanticLink,
)
from cde_json.normalize import (
    normalize_container_id,
    normalize_discipline,
    normalize_iso19650_status,
    stable_id,
)


def _match_container(
    containers_by_id: dict[str, ContainerRecord],
    containers_by_sha: dict[str, ContainerRecord],
    containers_by_file: dict[str, ContainerRecord],
    candidate_id: str = "",
    sha256: str = "",
    filename: str = "",
) -> ContainerRecord | None:
    if sha256 and sha256.lower() in containers_by_sha:
        return containers_by_sha[sha256.lower()]
    if candidate_id and candidate_id in containers_by_id:
        return containers_by_id[candidate_id]
    if filename and filename.lower() in containers_by_file:
        return containers_by_file[filename.lower()]
    if filename:
        norm = normalize_container_id(None, filename)
        if norm in containers_by_id:
            return containers_by_id[norm]
    return None


def _attach_artifact_ref(
    container: ContainerRecord,
    converter: str,
    rel: str,
    sha256: str = "",
    filename: str = "",
) -> None:
    container.linked_haparchida_artifacts.setdefault(converter, [])
    if rel not in container.linked_haparchida_artifacts[converter]:
        container.linked_haparchida_artifacts[converter].append(rel)
    for rev in container.revisions:
        if (sha256 and rev.sha256.lower() == sha256.lower()) or (filename and rev.filename.lower() == filename.lower()):
            rev.linked_haparchida_artifacts[converter] = rel


def _apply_correction(
    spine: ProjectSpine,
    container: ContainerRecord,
    field_name: str,
    observed_val: str,
    converter: str,
    artifact_ref: str,
    reason: str,
) -> bool:
    """Fill a missing/empty CDE container field from a verified sibling artifact with provenance."""
    if not observed_val:
        return False
    current = getattr(container, field_name, "")
    if not current or current == "Unknown":
        setattr(container, field_name, observed_val)
        corr = MetadataCorrection(
            field_name=field_name,
            previous_value=current,
            corrected_value=observed_val,
            source_converter=converter,
            source_artifact=artifact_ref,
            confidence="high",
            reason=reason,
        )
        container.corrections.append(corr)
        spine.events.append(
            LifecycleEvent(
                event_id=stable_id("ev", spine.project_id, container.container_id, "metadata_corrected", field_name, converter),
                event_type="metadata_corrected",
                timestamp=spine.generated_at,
                project_id=spine.project_id,
                container_id=container.container_id,
                cde_source_id=converter,
                from_state=str(current),
                to_state=observed_val,
                details={"field_name": field_name, "source_artifact": artifact_ref, "reason": reason},
            )
        )
        return True
    return False


def _read_yaml_frontmatter(md_path: Path) -> dict[str, Any]:
    text = md_path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    try:
        parsed = yaml.safe_load(parts[1])
        return parsed if isinstance(parsed, dict) else {}
    except yaml.YAMLError:
        return {}


def federate_workspace(spine: ProjectSpine, workspace_dir: str | Path) -> dict[str, int]:
    """Discover sibling haparchida-* outputs, match containers, correct missing metadata, and flag conflicts."""
    root = Path(workspace_dir)
    stats = {
        "ifc_json": 0,
        "vectorpdf_json": 0,
        "pdf_markdown": 0,
        "outlook_markdown": 0,
        "corrections": 0,
        "discrepancies": 0,
    }
    if not root.is_dir():
        return stats

    by_id: dict[str, ContainerRecord] = {c.container_id: c for c in spine.containers}
    by_sha: dict[str, ContainerRecord] = {}
    by_file: dict[str, ContainerRecord] = {}
    for c in spine.containers:
        if c.current_sha256:
            by_sha[c.current_sha256.lower()] = c
        for r in c.revisions:
            if r.sha256:
                by_sha[r.sha256.lower()] = c
            if r.filename:
                by_file[r.filename.lower()] = c

    for json_path in sorted(root.rglob("*.json")):
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue

        rel = json_path.relative_to(root).as_posix()
        schema = str(data.get("schema") or "")

        if schema.startswith("vectorpdf.drawing"):
            lpid = str(data.get("logical_plan_id") or "").strip()
            src = data.get("source", {}) if isinstance(data.get("source"), dict) else {}
            sha = str(src.get("sha256") or "").strip().lower()
            fname = str(src.get("filename") or "").strip()
            pk = data.get("plankopf", {}).get("fields", {}) if isinstance(data.get("plankopf"), dict) else {}
            matched = _match_container(by_id, by_sha, by_file, lpid, sha, fname)
            if not matched:
                continue
            stats["vectorpdf_json"] += 1
            _attach_artifact_ref(matched, "haparchida-vectorpdf-json", rel, sha, fname)
            spine.semantic_links.append(
                SemanticLink(
                    source_id=matched.container_id,
                    target_id=rel,
                    relation="LINKS_ARTIFACT",
                    source_type="Container",
                    target_type="VectorPdfArtifact",
                    provenance="haparchida-vectorpdf-json",
                    reason=f"Matched via {'sha256' if sha else 'logical_plan_id'}",
                )
            )
            disc = normalize_discipline(str(pk.get("discipline") or ""))
            lvl = str(pk.get("level") or "").strip()
            ptype = str(pk.get("plan_type") or "").strip()
            for fn, val, rsn in (
                ("discipline", disc, "Backfilled missing discipline from drawing Plankopf"),
                ("level", lvl, "Backfilled missing storey/level from drawing Plankopf"),
                ("document_type", ptype, "Backfilled missing document_type from drawing Plankopf"),
            ):
                if _apply_correction(spine, matched, fn, val, "haparchida-vectorpdf-json", rel, rsn):
                    stats["corrections"] += 1

            pk_raw_status = str(pk.get("status_suitability") or pk.get("status") or "").strip()
            if pk_raw_status:
                pk_norm_status, _ = normalize_iso19650_status(pk_raw_status)
                if pk_norm_status != "Unknown" and matched.current_status != "Unknown" and pk_norm_status != matched.current_status:
                    flag = DiscrepancyFlag(
                        discrepancy_id=stable_id("disc", matched.container_id, "status", rel),
                        type="status_mismatch_register_vs_plankopf",
                        container_id=matched.container_id,
                        field_name="current_status",
                        cde_value=matched.current_status,
                        other_value=f"{pk_norm_status} ({pk_raw_status})",
                        other_source=f"haparchida-vectorpdf-json:{rel}",
                        severity="warning",
                        note="CDE register status disagrees with on-sheet Plankopf status; inspect before release.",
                    )
                    matched.discrepancies.append(flag)
                    spine.discrepancies.append(flag)
                    stats["discrepancies"] += 1
                    spine.semantic_links.append(
                        SemanticLink(
                            source_id=matched.container_id,
                            target_id=rel,
                            relation="CONTRADICTS_METADATA",
                            source_type="Container",
                            target_type="VectorPdfArtifact",
                            provenance="haparchida-vectorpdf-json",
                            reason=f"CDE={matched.current_status} vs Plankopf={pk_norm_status}",
                        )
                    )

        elif "ifc_class_counts" in data or "file_schema" in data or data.get("converter") == "haparchida-ifc-json":
            src = data.get("source", {}) if isinstance(data.get("source"), dict) else data
            sha = str(src.get("sha256") or "").strip().lower()
            fname = str(src.get("filename") or "").strip()
            cid = str(data.get("container_id") or "").strip()
            matched = _match_container(by_id, by_sha, by_file, cid, sha, fname)
            if not matched:
                continue
            stats["ifc_json"] += 1
            _attach_artifact_ref(matched, "haparchida-ifc-json", rel, sha, fname)
            spine.semantic_links.append(
                SemanticLink(
                    source_id=matched.container_id,
                    target_id=rel,
                    relation="LINKS_ARTIFACT",
                    source_type="Container",
                    target_type="IfcModelArtifact",
                    provenance="haparchida-ifc-json",
                    reason=f"Matched IFC manifest ({data.get('file_schema', 'IFC')})",
                )
            )
            if _apply_correction(spine, matched, "document_type", "BIM_IFC", "haparchida-ifc-json", rel, "Confirmed IFC BIM model type from haparchida-ifc-json manifest"):
                stats["corrections"] += 1
            if data.get("discipline"):
                if _apply_correction(spine, matched, "discipline", normalize_discipline(str(data["discipline"])), "haparchida-ifc-json", rel, "Backfilled discipline from IFC manifest"):
                    stats["corrections"] += 1

    for cat_path in sorted(root.rglob("catalog.jsonl")):
        rel_cat = cat_path.relative_to(root).as_posix()
        for line in cat_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            sha = str(rec.get("sha256") or "").strip().lower()
            fname = str(rec.get("filename") or rec.get("source_file") or "").strip()
            cid = str(rec.get("container_id") or rec.get("doc_id") or "").strip()
            matched = _match_container(by_id, by_sha, by_file, cid, sha, fname)
            if not matched:
                continue
            stats["pdf_markdown"] += 1
            ref = f"{rel_cat}#{rec.get('doc_id', fname)}"
            _attach_artifact_ref(matched, "haparchida-pdf-markdown", ref, sha, fname)
            spine.semantic_links.append(
                SemanticLink(
                    source_id=matched.container_id,
                    target_id=ref,
                    relation="LINKS_ARTIFACT",
                    source_type="Container",
                    target_type="PdfMarkdownArtifact",
                    provenance="haparchida-pdf-markdown",
                    reason="Matched report/permit/spec via catalog.jsonl",
                )
            )
            if rec.get("document_type"):
                if _apply_correction(spine, matched, "document_type", str(rec["document_type"]), "haparchida-pdf-markdown", ref, "Backfilled document_type from PDF-Markdown catalog"):
                    stats["corrections"] += 1

    for md_path in sorted(root.rglob("*.md")):
        fm = _read_yaml_frontmatter(md_path)
        if not fm or ("thread" not in fm and "outlook" not in (fm.get("tags") or [])):
            continue
        rel = md_path.relative_to(root).as_posix()
        attachments = fm.get("attachments") or []
        subject = str(fm.get("subject") or "")
        for att in attachments:
            att_name = str(att).split(" (")[0].strip()
            matched = _match_container(by_id, by_sha, by_file, "", "", att_name)
            if not matched:
                for cid_key, c_obj in by_id.items():
                    if cid_key in subject:
                        matched = c_obj
                        break
            if not matched:
                continue
            stats["outlook_markdown"] += 1
            _attach_artifact_ref(matched, "haparchida-outlook-markdown", rel, "", att_name)
            spine.semantic_links.append(
                SemanticLink(
                    source_id=matched.container_id,
                    target_id=rel,
                    relation="LINKS_ARTIFACT",
                    source_type="Container",
                    target_type="OutlookEmailThread",
                    provenance="haparchida-outlook-markdown",
                    reason=f"Email attachment/subject match ({fm.get('thread', subject)})",
                )
            )

    spine.events.sort(key=lambda e: (e.timestamp or "9999", e.event_id))
    return stats
