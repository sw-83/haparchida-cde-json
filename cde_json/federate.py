# SPDX-License-Identifier: Apache-2.0
"""Independent cross-haparchida semantic federator and provenance-tracked metadata corrector.

Consumes the plain-file outputs of the published sibling converters (experimental, `--link-workspace`):
- haparchida-ifc-json: `00_manifest.json` with `format: "haparchida-ifc-manifest"`; matched by `source.sha256`,
  then `source.filename`
- haparchida-vectorpdf-json: `*.json` with `schema: vectorpdf.drawing/*`; matched by `sha256`, then
  `logical_plan_candidate`, then `source_filename`; the title block is `pages[*].plankopf.fields`
- haparchida-pdf-markdown: `_library/catalog.jsonl` rows that carry `slug` and `record` (other catalogs, such as
  the ones cde-json and vectorpdf-json write, are skipped); matched by `sha256`, then the file name of `source`
- haparchida-outlook-markdown: `*.md` notes with YAML front matter `thread` or tag `outlook`; matched by attachment
  file name (the trailing size such as ` (245 KB)` is removed) and by container IDs named in the subject (case-insensitive;
  a longer ID wins over a shorter one inside it); one link per note and container, also for notes without attachments

Large JSON files (above 8 MB, such as ifc-json's compact and ifcJSON tracks) are parsed only when their first 4 KB
name a format read here, so a workspace with big models stays fast.

Never mutates sibling outputs; enriches missing CDE fields with MetadataCorrection provenance
and flags conflicts (e.g., Published vs. Vorabzug) in discrepancies[] without silent overwrites.
"""

from __future__ import annotations

import json
import re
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


def _plankopf_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Title-block fields of a vectorpdf-json record: the first page whose `plankopf.fields` is not empty."""
    for page in data.get("pages") or []:
        pk = page.get("plankopf") if isinstance(page, dict) else None
        if isinstance(pk, dict) and isinstance(pk.get("fields"), dict) and pk["fields"]:
            return pk["fields"]
    return {}


def _find_revision(container: ContainerRecord, sha256: str = "", filename: str = "", revision: str = ""):
    """The register revision an artifact belongs to: by SHA-256, then file name, then revision label."""
    for rev in container.revisions:
        if sha256 and rev.sha256 and rev.sha256.lower() == sha256.lower():
            return rev
    for rev in container.revisions:
        if filename and rev.filename and rev.filename.lower() == filename.lower():
            return rev
    label = revision.strip().upper()
    for rev in container.revisions:
        if label and rev.revision_id.strip().upper() == label:
            return rev
    return None


_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_ATTACHMENT_SIZE_RE = re.compile(r"\s+\([^()]*\)\s*$")
_JSON_MARKERS = ('"vectorpdf.drawing', '"haparchida-ifc-manifest"')
_JSON_PEEK_BYTES = 4096
_JSON_FULL_PARSE_MAX_BYTES = 8 * 1024 * 1024


def _read_yaml_frontmatter(md_path: Path) -> dict[str, Any]:
    """YAML front matter: from the first line `---` to the next line that is exactly `---` (not any `---` in a value)."""
    text = md_path.read_text(encoding="utf-8", errors="replace").lstrip("\ufeff")
    m = _FRONTMATTER_RE.match(text)
    if not m:
        return {}
    try:
        parsed = yaml.safe_load(m.group(1))
        return parsed if isinstance(parsed, dict) else {}
    except yaml.YAMLError:
        return {}


def _attachment_file_name(entry: Any) -> str:
    """`"Plan (1).pdf (245 KB)"` -> `"Plan (1).pdf"`: only the trailing size that outlook-markdown appends is removed."""
    return _ATTACHMENT_SIZE_RE.sub("", str(entry)).strip()


def _containers_named_in(text: str, by_id: dict[str, ContainerRecord]) -> list[ContainerRecord]:
    """Containers whose ID appears in `text` (case-insensitive); an ID found only inside a longer matched ID is ignored."""
    hay = text.upper()
    found: list[tuple[int, int, ContainerRecord]] = []
    for cid in sorted(by_id, key=len, reverse=True):
        key = cid.upper()
        if not key:
            continue
        start = hay.find(key)
        while start != -1:
            end = start + len(key)
            if not any(s <= start and end <= e for s, e, _ in found):
                found.append((start, end, by_id[cid]))
                break
            start = hay.find(key, start + 1)
    return [c for _, _, c in sorted(found, key=lambda x: x[0])]


def _load_candidate_json(json_path: Path) -> Any:
    """Parse a workspace JSON file, skipping large files whose head names none of the formats read here."""
    try:
        size = json_path.stat().st_size
        if size > _JSON_FULL_PARSE_MAX_BYTES:
            with json_path.open("rb") as fh:
                head = fh.read(_JSON_PEEK_BYTES).decode("utf-8", errors="replace")
            if not any(marker in head for marker in _JSON_MARKERS):
                return None
        return json.loads(json_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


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
        data = _load_candidate_json(json_path)
        if not isinstance(data, dict):
            continue

        rel = json_path.relative_to(root).as_posix()
        schema = str(data.get("schema") or "")

        if schema.startswith("vectorpdf.drawing"):
            sha = str(data.get("sha256") or "").strip().lower()
            fname = str(data.get("source_filename") or "").strip()
            lpid = str(data.get("logical_plan_candidate") or "").strip()
            pk = _plankopf_fields(data)
            matched = _match_container(by_id, by_sha, by_file, lpid, sha, fname)
            if not matched:
                continue
            stats["vectorpdf_json"] += 1
            _attach_artifact_ref(matched, "haparchida-vectorpdf-json", rel, sha, fname)
            rev = _find_revision(matched, sha, fname, str(pk.get("revision") or ""))
            if rev is not None:
                rev.linked_haparchida_artifacts["haparchida-vectorpdf-json"] = rel
            spine.semantic_links.append(
                SemanticLink(
                    source_id=matched.container_id,
                    target_id=rel,
                    relation="LINKS_ARTIFACT",
                    source_type="Container",
                    target_type="VectorPdfArtifact",
                    provenance="haparchida-vectorpdf-json",
                    reason=f"Matched via {'sha256' if sha and sha in by_sha else 'logical_plan_candidate or file name'}",
                )
            )
            # Compare the title block with the register revision it belongs to (never with the container's latest
            # status: an older sheet legitimately shows an older status).
            pk_raw_status = str(pk.get("status") or "").strip()
            if pk_raw_status and rev is not None:
                pk_norm_status, _ = normalize_iso19650_status(pk_raw_status)
                if pk_norm_status != "Unknown" and rev.status != "Unknown" and pk_norm_status != rev.status:
                    flag = DiscrepancyFlag(
                        discrepancy_id=stable_id("disc", matched.container_id, "status", rev.revision_id, rel),
                        type="status_mismatch_register_vs_plankopf",
                        container_id=matched.container_id,
                        field_name="status",
                        cde_value=f"{rev.status} (revision {rev.revision_id})",
                        other_value=f"{pk_norm_status} ({pk_raw_status})",
                        other_source=f"haparchida-vectorpdf-json:{rel}",
                        severity="warning",
                        note="CDE register status disagrees with the status printed in the drawing title block; inspect before release.",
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
                            reason=f"CDE={rev.status} vs title block={pk_norm_status} (revision {rev.revision_id})",
                        )
                    )

        elif data.get("format") == "haparchida-ifc-manifest":
            src = data.get("source", {}) if isinstance(data.get("source"), dict) else {}
            sha = str(src.get("sha256") or "").strip().lower()
            fname = str(src.get("filename") or "").strip()
            matched = _match_container(by_id, by_sha, by_file, "", sha, fname)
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
                    reason=f"Matched IFC manifest ({src.get('schema', 'IFC')})",
                )
            )
            if _apply_correction(spine, matched, "document_type", "BIM_IFC", "haparchida-ifc-json", rel, "Confirmed IFC BIM model type from haparchida-ifc-json manifest"):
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
            if not isinstance(rec, dict) or not rec.get("slug") or not rec.get("record"):
                continue  # not a haparchida-pdf-markdown catalog row (cde-json and vectorpdf-json write catalogs too)
            sha = str(rec.get("sha256") or "").strip().lower()
            fname = Path(str(rec.get("source") or "")).name
            matched = _match_container(by_id, by_sha, by_file, "", sha, fname)
            if not matched:
                continue
            stats["pdf_markdown"] += 1
            ref = f"{rel_cat}#{rec['slug']}"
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

    for md_path in sorted(root.rglob("*.md")):
        fm = _read_yaml_frontmatter(md_path)
        if not fm or ("thread" not in fm and "outlook" not in (fm.get("tags") or [])):
            continue
        rel = md_path.relative_to(root).as_posix()
        attachments = fm.get("attachments") or []
        if not isinstance(attachments, list):
            attachments = [attachments]
        subject = str(fm.get("subject") or "")
        # Attachments first (by file name), then every container named in the subject; one link per container.
        matches: list[tuple[ContainerRecord, str, str]] = []
        for att in attachments:
            att_name = _attachment_file_name(att)
            matched = _match_container(by_id, by_sha, by_file, "", "", att_name) if att_name else None
            if matched is not None:
                matches.append((matched, att_name, f"attachment {att_name}"))
        for matched in _containers_named_in(subject, by_id):
            matches.append((matched, "", "container ID in the subject"))
        seen: set[str] = set()
        for matched, att_name, how in matches:
            if matched.container_id in seen:
                continue
            seen.add(matched.container_id)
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
                    reason=f"E-mail note matched by {how} ({fm.get('thread', subject)})",
                )
            )

    spine.events.sort(key=lambda e: (e.timestamp or "9999", e.event_id))
    return stats
