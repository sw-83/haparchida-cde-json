# SPDX-License-Identifier: Apache-2.0
"""3-tier multi-CDE handover reconciliation and lifecycle event synthesis."""

from __future__ import annotations

from pathlib import Path
import re

import yaml

from cde_json.models import (
    ContainerRecord,
    DiscrepancyFlag,
    LifecycleEvent,
    ProjectSpine,
    RevisionRecord,
    SemanticLink,
    StakeholderOrg,
)
from cde_json.normalize import ASSUMED_REVISION, stable_id, usable_hash

_ISO_REV_RE = re.compile(r"^(P|C)(\d+)(?:\.(\d+))?$", re.I)
_NEGATED_REJECTION_RE = re.compile(
    r"\b(?:no|not|without|ohne|kein\w*)\s+(?:reject(?:ed|ion)?|revision\s+(?:needed|required))\b",
    re.I,
)
_REJECTION_RE = re.compile(
    r"(?<![a-z])(reject(?:ed|ion)?|abgelehnt|not\s+approved|nicht\s+(?:freigegeben|genehmigt)|revise\s+and\s+resubmit|"
    r"revision\s+required|zur\s+überarbeitung|zur\s+ueberarbeitung|nachbesserung)(?![a-z])",
    re.I,
)


_APPROVAL_RE = re.compile(r"approv|freigegeben|genehmigt|freigabe\s+erteilt", re.I)
_NO_APPROVAL_YET_RE = re.compile(
    r"\b(?:await\w*|pending|subject\s+to|before|for|requires?)(?:\s+\w+)?\s+approval\b"
    r"|\b(?:no|not|without|nicht|ohne|keine|never)\s+(?:(?:yet|been|mehr|noch)\s+)*(?:approv\w*|freigegeben|genehmigt|freigabe)"
    r"|\b(?:to|will|must|can|cannot)\s+be\s+approved|\bunapproved|\b(?:freigegeben|genehmigt)\s+(?:werden|wird)\b"
    r"|\b(?:vor|zur|erwarte\w*)\s+(?:freigabe|genehmigung)(?!\s+erteilt)"
    r"|\bapproval\s+(?:is\s+)?(?:pending|required|outstanding|needed)\b",
    re.I,
)


def _revision_sort_key(rev_id: str) -> tuple:
    """Semantic + natural revision sort key: P01 < P02 < P10 < C01 < C02; Rev2 < Rev10."""
    text = (rev_id or "").strip()
    m = _ISO_REV_RE.match(text)
    if m:
        stage = 0 if m.group(1).upper() == "P" else 1
        major = int(m.group(2))
        minor = int(m.group(3) or 0)
        return (0, stage, major, minor, text.upper())
    parts = tuple((0, int(tok)) if tok.isdigit() else (1, tok.upper()) for tok in re.split(r"(\d+)", text) if tok)
    return (1, 0, parts, text.upper())


def _is_rejection_outcome(outcome: str) -> bool:
    cleaned = _NEGATED_REJECTION_RE.sub(" ", outcome or "")
    return bool(_REJECTION_RE.search(cleaned))


def _is_approval_outcome(outcome: str) -> bool:
    return bool(_APPROVAL_RE.search(_NO_APPROVAL_YET_RE.sub(" ", outcome or "")))


def _is_assumed(rev: RevisionRecord) -> bool:
    """The source names no revision; the label was made up by the adapter."""
    return (rev.provenance.get("revision_id") or {}).get("note") == ASSUMED_REVISION


def _is_inferred_status(rev: RevisionRecord) -> bool:
    return (rev.provenance.get("status") or {}).get("source_adapter") == "inferred_from_revision_label"


def _scheme(rev_id: str) -> tuple:
    """Two revision labels can be put in order only when they are built the same way (P01/C02, a/b, Rev2/Rev10)."""
    text = (rev_id or "").strip()
    if _ISO_REV_RE.match(text):
        return ("iso",)
    if len(text) == 1 and text.isalpha():
        return ("letter",)
    return tuple("#" if tok.isdigit() else tok.upper() for tok in re.split(r"(\d+)", text) if tok)


def order_revisions(revisions: list[RevisionRecord]) -> list[RevisionRecord]:
    """Oldest first. Dates of a register decide; the time of a file on disk is no upload date and a missing date
    says nothing, so such records take the place their revision label gives them."""

    def is_dated(r: RevisionRecord) -> bool:
        return bool(r.uploaded_at) and r.source_adapter != "folder_iso19650"

    key = lambda r: (r.uploaded_at, _revision_sort_key(r.revision_id), r.cde_source_id)  # noqa: E731
    out = sorted((r for r in revisions if is_dated(r)), key=key)
    for rev in sorted((r for r in revisions if not is_dated(r)), key=key):
        place = None
        if not _is_assumed(rev):
            label, scheme = _revision_sort_key(rev.revision_id), _scheme(rev.revision_id)
            alike = [i for i, o in enumerate(out) if not _is_assumed(o) and _scheme(o.revision_id) == scheme]
            same = [i for i in alike if _revision_sort_key(out[i].revision_id) == label]
            older = [i for i in alike if _revision_sort_key(out[i].revision_id) < label]
            if same:
                place = same[-1] + 1
            elif older:
                place = older[-1] + 1
            elif alike:
                place = alike[0]
        if place is None:        # nothing to compare the label with: by date, undated first; a made-up label never on top
            named = [i for i, o in enumerate(out) if not _is_assumed(o)]
            earlier = [i for i, o in enumerate(out) if o.uploaded_at <= rev.uploaded_at]
            place = named[0] if _is_assumed(rev) and named else (earlier[-1] + 1 if earlier else 0)
        out.insert(place, rev)
    return out


def load_id_mapping(mapping_path: str | Path | None) -> dict[str, str]:
    """Load optional explicit old_container_id -> canonical_container_id YAML map."""
    if not mapping_path:
        return {}
    data = yaml.safe_load(Path(mapping_path).read_text(encoding="utf-8")) or {}
    if isinstance(data, dict) and isinstance(data.get("container_id_map"), dict):
        return {str(k): str(v) for k, v in data["container_id_map"].items()}
    if isinstance(data, dict):
        return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
    return {}


def _find_renames(ordered: list[RevisionRecord], id_map: dict[str, str]) -> dict[str, str]:
    """Renamed ID -> the ID it had first, for IDs that another source gives to the same file.

    It is no rename when one source lists both IDs, or lists the file under several IDs (one data sheet, two types).
    """
    sources: dict[str, set[str]] = {}
    ids_of_file: dict[tuple[str, str], set[str]] = {}
    for rev in ordered:
        cid = id_map.get(rev.container_id, rev.container_id)
        sources.setdefault(cid, set()).add(rev.cde_source_id)
        if usable_hash(rev.sha256):
            ids_of_file.setdefault((usable_hash(rev.sha256), rev.cde_source_id), set()).add(cid)
    shared_files = {sha for (sha, _), ids in ids_of_file.items() if len(ids) > 1}

    renames: dict[str, str] = {}
    first_seen: dict[str, str] = {}
    for rev in ordered:
        sha = usable_hash(rev.sha256)
        if not sha or sha in shared_files:
            continue
        cid = id_map.get(rev.container_id, rev.container_id)
        old, new = _first_id(first_seen.setdefault(sha, cid), renames), _first_id(cid, renames)
        if old != new and not sources[old] & sources[new]:
            renames[new] = old
            sources[old] |= sources[new]
    return renames


def _first_id(container_id: str, renames: dict[str, str]) -> str:
    while container_id in renames:
        container_id = renames[container_id]
    return container_id


def reconcile_revisions(
    spine: ProjectSpine,
    revisions: list[RevisionRecord],
    explicit_id_map: dict[str, str] | None = None,
) -> ProjectSpine:
    """Group revisions into canonical containers across CDE migrations without overwriting history."""
    id_map = explicit_id_map or {}
    sha_to_canonical: dict[str, tuple[str, str]] = {}  # sha256 -> (canonical container ID, CDE source)
    containers_by_id: dict[str, ContainerRecord] = {c.container_id: c for c in spine.containers}

    # Dated revisions sort chronologically first; undated container observations sort before dated ones of the same ID
    ordered = sorted(
        revisions,
        key=lambda r: (0 if not r.uploaded_at else 1, r.uploaded_at, r.cde_source_id, r.container_id, r.revision_id),
    )
    # A file without a revision in its name takes the revision another source gives for the same content.
    known_revs: dict[str, set[str]] = {}
    for rev in revisions:
        if usable_hash(rev.sha256) and not _is_assumed(rev):
            known_revs.setdefault(usable_hash(rev.sha256), set()).add(rev.revision_id)
    for rev in revisions:
        labels = known_revs.get(usable_hash(rev.sha256), set()) if _is_assumed(rev) else set()
        if len(labels) == 1:
            rev.revision_id = next(iter(labels))
            rev.provenance["revision_id"] = {**rev.provenance["revision_id"], "value": rev.revision_id, "note": "from_another_source_with_the_same_sha256"}

    renames = _find_renames(ordered, id_map)

    for rev in ordered:
        raw_cid = rev.container_id
        canonical_id = id_map.get(raw_cid, raw_cid)
        migrated_from = ""

        # Tier 1: exact SHA-256 match reconciles renamed IDs across CDE handovers. Within one source, two IDs
        # with the same file are two containers (e.g. one product data sheet listed for two types), not a rename.
        sha = usable_hash(rev.sha256)
        matched = sha_to_canonical.get(sha) if sha else None
        if matched and matched[0] != canonical_id and matched[1] != rev.cde_source_id:
            migrated_from = canonical_id
            canonical_id = matched[0]
        elif raw_cid in id_map and id_map[raw_cid] != raw_cid:
            migrated_from = raw_cid
        canonical_id = _first_id(canonical_id, renames)      # later revisions follow the renamed container
        if migrated_from == canonical_id:
            migrated_from = ""

        if sha and sha not in sha_to_canonical:
            sha_to_canonical[sha] = (canonical_id, rev.cde_source_id)

        if canonical_id not in containers_by_id:
            containers_by_id[canonical_id] = ContainerRecord(
                container_id=canonical_id,
                title=str(rev.unmapped_vendor_fields.get("_title_observed", "") or rev.filename or canonical_id),
                discipline=rev.discipline,
                document_type=rev.document_type,
                level=rev.level,
            )

        container = containers_by_id[canonical_id]
        rev.container_id = canonical_id
        container.revisions.append(rev)
        if rev.cde_source_id and rev.cde_source_id not in container.cde_sources:
            container.cde_sources.append(rev.cde_source_id)
        if migrated_from and migrated_from not in container.migrated_from_ids:
            container.migrated_from_ids.append(migrated_from)
            spine.semantic_links.append(
                SemanticLink(
                    source_id=canonical_id,
                    target_id=migrated_from,
                    relation="MIGRATED_FROM",
                    source_type="Container",
                    target_type="Container",
                    provenance=rev.cde_source_id,
                    reason=f"Reconciled across CDE handover via sha256={rev.sha256[:12]}" if rev.sha256 else "Explicit YAML id map",
                )
            )
            spine.events.append(
                LifecycleEvent(
                    event_id=stable_id("ev", spine.project_id, canonical_id, migrated_from, rev.cde_source_id),
                    event_type="cde_migrated",
                    timestamp=rev.uploaded_at or spine.generated_at,
                    project_id=spine.project_id,
                    container_id=canonical_id,
                    revision_id=rev.revision_id,
                    cde_source_id=rev.cde_source_id,
                    actor=rev.uploaded_by,
                    phase=rev.phase,
                    from_state=migrated_from,
                    to_state=canonical_id,
                    details={"sha256": rev.sha256},
                )
            )

        obs_title = str(rev.unmapped_vendor_fields.get("_title_observed", "")).strip()
        if obs_title and (not container.title or container.title == container.container_id or container.title.endswith(".pdf")):
            container.title = obs_title
        if not container.discipline and rev.discipline:
            container.discipline = rev.discipline
        if not container.document_type and rev.document_type:
            container.document_type = rev.document_type
        if not container.level and rev.level:
            container.level = rev.level
        if rev.unmapped_vendor_fields:
            for k, v in rev.unmapped_vendor_fields.items():
                if not k.startswith("_"):
                    container.unmapped_vendor_fields[k] = v

    stakeholder_map: dict[str, StakeholderOrg] = {s.name: s for s in spine.stakeholders}

    def record_stakeholder(actor: str, discipline: str, phase: str, data_role: str) -> None:
        if not actor or not actor.strip():
            return
        org_key = actor.strip()
        if org_key not in stakeholder_map:
            stakeholder_map[org_key] = StakeholderOrg(
                org_id=stable_id("ORG", org_key),
                name=org_key,
                discipline=discipline,
            )
        org = stakeholder_map[org_key]
        if discipline and not org.discipline:
            org.discipline = discipline
        if data_role not in org.roles:
            org.roles.append(data_role)
        ph = phase or "Unspecified"
        org.lifecycle_roles.setdefault(ph, [])
        if data_role not in org.lifecycle_roles[ph]:
            org.lifecycle_roles[ph].append(data_role)

    # one event per id and one link per (source, target, relation), even when several sources
    # report the same revision or BCF topic
    seen_events: set[str] = {e.event_id for e in spine.events}
    seen_links: set[tuple[str, str, str]] = {(l.source_id, l.target_id, l.relation) for l in spine.semantic_links}

    def add_event(event: LifecycleEvent) -> None:
        if event.event_id not in seen_events:
            seen_events.add(event.event_id)
            spine.events.append(event)

    def add_link(link: SemanticLink) -> None:
        key = (link.source_id, link.target_id, link.relation)
        if key not in seen_links:
            seen_links.add(key)
            spine.semantic_links.append(link)

    for container in sorted(containers_by_id.values(), key=lambda c: c.container_id):
        container.revisions = order_revisions(container.revisions)
        prev_status = ""
        prev_rev_id = ""
        # revisions in the order they first appear; a later source re-reporting an older
        # revision (for example a folder scan dated by file time) does not extend the chain
        chain_revs: set[str] = set()
        seen_rev_hashes: dict[tuple[str, str], tuple[str, str]] = {}
        seen_changes: dict[tuple, int] = {}      # WIP -> Shared -> WIP -> Shared: the second change is an event of its own

        rolling_phase = container.current_phase
        # status, suitability and checksum belong to one revision: nothing is carried over from an older one
        latest_id = container.revisions[-1].revision_id if container.revisions else ""
        current = [r for r in container.revisions if r.revision_id == latest_id]
        rolling_status = rolling_suitability = rolling_sha = ""
        stated = any(r.status and r.status != "Unknown" and not _is_inferred_status(r) for r in current)
        for rev in current:
            if rev.status and rev.status != "Unknown" and not (stated and _is_inferred_status(rev)):
                if rolling_status and rev.status != rolling_status and not rev.suitability:
                    rolling_suitability = ""      # a code such as S3 belongs to the status it was given with
                rolling_status = rev.status
            rolling_suitability = rev.suitability or rolling_suitability
            rolling_sha = usable_hash(rev.sha256) or rolling_sha

        for idx, rev in enumerate(container.revisions):
            # Detect conflicting SHA-256 hashes claiming the exact same revision_id across CDEs
            # (a PDF and a DWG of one revision are two files, not two versions of one)
            if usable_hash(rev.sha256) and not _is_assumed(rev):
                suffix = Path(rev.filename).suffix.lower()
                seen_key = next((k for k in seen_rev_hashes if k[0] == rev.revision_id and (k[1] == suffix or not k[1] or not suffix)),
                                (rev.revision_id, suffix))
                if seen_key in seen_rev_hashes:
                    prior_sha, prior_src = seen_rev_hashes[seen_key]
                    if prior_sha.lower() != rev.sha256.lower():
                        flag = DiscrepancyFlag(
                            discrepancy_id=stable_id("disc", container.container_id, rev.revision_id, prior_sha, rev.sha256),
                            type="sha256_mismatch_same_revision",
                            container_id=container.container_id,
                            field_name="sha256",
                            cde_value=f"{prior_sha[:12]} ({prior_src})",
                            other_value=f"{rev.sha256[:12]} ({rev.cde_source_id})",
                            other_source=rev.cde_source_id,
                            severity="warning",
                            note=f"Revision '{rev.revision_id}' has different binary SHA-256 across CDE sources.",
                        )
                        container.discrepancies.append(flag)
                        spine.discrepancies.append(flag)
                else:
                    seen_rev_hashes[seen_key] = (rev.sha256, rev.cde_source_id)

            ts = rev.uploaded_at or spine.generated_at
            ev_type = "container_created" if idx == 0 else "revision_uploaded"
            spine.events.append(
                LifecycleEvent(
                    event_id=stable_id("ev", spine.project_id, container.container_id, rev.revision_id, ev_type, rev.cde_source_id),
                    event_type=ev_type,
                    timestamp=ts,
                    project_id=spine.project_id,
                    container_id=container.container_id,
                    revision_id=rev.revision_id,
                    cde_source_id=rev.cde_source_id,
                    actor=rev.uploaded_by,
                    phase=rev.phase,
                    from_state=prev_status,
                    to_state=rev.status,
                    details={"suitability": rev.suitability, "raw_status": rev.raw_status, "sha256": rev.sha256},
                )
            )
            is_new_revision = rev.revision_id not in chain_revs
            if is_new_revision and prev_rev_id and prev_rev_id != rev.revision_id:
                add_link(
                    SemanticLink(
                        source_id=f"{container.container_id}@{rev.revision_id}",
                        target_id=f"{container.container_id}@{prev_rev_id}",
                        relation="SUPERSEDES",
                        source_type="Revision",
                        target_type="Revision",
                        provenance=rev.cde_source_id,
                        reason="Chronological revision chain",
                    )
                )
            if prev_status and rev.status != "Unknown" and rev.status != prev_status:
                change = ("status_changed", prev_status, rev.status, rev.cde_source_id)
                seen_changes[rev.revision_id, change] = nth = seen_changes.get((rev.revision_id, change), 0) + 1
                spine.events.append(
                    LifecycleEvent(
                        event_id=stable_id("ev", spine.project_id, container.container_id, rev.revision_id, *change, *([nth] if nth > 1 else [])),
                        event_type="status_changed",
                        timestamp=rev.approved_at or rev.reviewed_at or ts,
                        project_id=spine.project_id,
                        container_id=container.container_id,
                        revision_id=rev.revision_id,
                        cde_source_id=rev.cde_source_id,
                        actor=rev.approved_by or rev.reviewed_by or rev.uploaded_by,
                        phase=rev.phase,
                        from_state=prev_status,
                        to_state=rev.status,
                    )
                )

            if _is_rejection_outcome(rev.review_outcome):
                spine.events.append(
                    LifecycleEvent(
                        event_id=stable_id("ev", spine.project_id, container.container_id, rev.revision_id, "rejected", rev.cde_source_id),
                        event_type="rejected",
                        timestamp=rev.reviewed_at or ts,
                        project_id=spine.project_id,
                        container_id=container.container_id,
                        revision_id=rev.revision_id,
                        cde_source_id=rev.cde_source_id,
                        actor=rev.reviewed_by,
                        phase=rev.phase,
                        details={"outcome": rev.review_outcome, "comments": rev.review_comments},
                    )
                )
            elif rev.status == "Published" or _is_approval_outcome(rev.review_outcome):
                spine.events.append(
                    LifecycleEvent(
                        event_id=stable_id("ev", spine.project_id, container.container_id, rev.revision_id, "approved", rev.cde_source_id),
                        event_type="approved",
                        timestamp=rev.approved_at or rev.reviewed_at or ts,
                        project_id=spine.project_id,
                        container_id=container.container_id,
                        revision_id=rev.revision_id,
                        cde_source_id=rev.cde_source_id,
                        actor=rev.approved_by or rev.reviewed_by,
                        phase=rev.phase,
                        to_state="Published",
                    )
                )

            record_stakeholder(rev.uploaded_by, rev.discipline or container.discipline, rev.phase, "data_provider")
            record_stakeholder(rev.reviewed_by, "", rev.phase, "data_user")
            record_stakeholder(rev.approved_by, "", rev.phase, "data_user")

            if rev.phase:
                rolling_phase = rev.phase
            if rev.status and rev.status != "Unknown":
                prev_status = rev.status
            if is_new_revision:
                chain_revs.add(rev.revision_id)
                prev_rev_id = rev.revision_id

        latest = container.revisions[-1]
        container.current_phase = rolling_phase
        container.current_status = rolling_status or "Unknown"
        container.current_suitability = rolling_suitability
        container.current_revision = latest.revision_id
        container.current_sha256 = rolling_sha

    # BCF 2.1 document references name a file; resolve file names to the container that holds that file
    by_filename: dict[str, set[str]] = {}
    for cid, container in containers_by_id.items():
        for rev in container.revisions:
            if rev.filename:
                by_filename.setdefault(rev.filename.replace("\\", "/").rsplit("/", 1)[-1].casefold(), set()).add(cid)
    for issue in spine.bcf_issues:
        resolved: list[str] = []
        for ref in issue.linked_container_ids:
            hits = by_filename.get(ref.casefold(), set()) if ref not in containers_by_id else set()
            for cid in (sorted(hits) if hits else [ref]):
                if cid not in resolved:
                    resolved.append(cid)
        issue.linked_container_ids = resolved

    for issue in spine.bcf_issues:
        add_event(
            LifecycleEvent(
                event_id=stable_id("ev", spine.project_id, issue.topic_guid, "bcf_opened"),
                event_type="bcf_opened",
                timestamp=issue.creation_date or spine.generated_at,
                project_id=spine.project_id,
                container_id=issue.linked_container_ids[0] if issue.linked_container_ids else "",
                cde_source_id=issue.cde_source_id,
                actor=issue.creation_author,
                phase=issue.stage,
                to_state=issue.status,
                details={"title": issue.title, "topic_guid": issue.topic_guid},
            )
        )
        if issue.status.lower() in ("closed", "resolved", "done"):
            add_event(
                LifecycleEvent(
                    event_id=stable_id("ev", spine.project_id, issue.topic_guid, "bcf_resolved"),
                    event_type="bcf_resolved",
                    timestamp=issue.modified_date or issue.creation_date or spine.generated_at,
                    project_id=spine.project_id,
                    container_id=issue.linked_container_ids[0] if issue.linked_container_ids else "",
                    cde_source_id=issue.cde_source_id,
                    actor=issue.assigned_to or issue.creation_author,
                    phase=issue.stage,
                    to_state=issue.status,
                    details={"topic_guid": issue.topic_guid},
                )
            )
        for cid in issue.linked_container_ids:
            if cid in containers_by_id:
                for rev in containers_by_id[cid].revisions:
                    if issue.topic_guid not in rev.linked_bcf_ids:
                        rev.linked_bcf_ids.append(issue.topic_guid)
            add_link(
                SemanticLink(
                    source_id=issue.topic_guid,
                    target_id=cid,
                    relation="TRACKS_ISSUE",
                    source_type="BcfIssue",
                    target_type="Container",
                    provenance=issue.cde_source_id,
                    reason="BCF document reference",
                )
            )
        for ifc_guid in issue.affected_ifc_guids:
            add_link(
                SemanticLink(
                    source_id=issue.topic_guid,
                    target_id=ifc_guid,
                    relation="AFFECTS_IFC_ELEMENT",
                    source_type="BcfIssue",
                    target_type="IfcElement",
                    provenance=issue.cde_source_id,
                    reason="BCF viewpoint component selection",
                )
            )

    spine.containers = sorted(containers_by_id.values(), key=lambda c: c.container_id)
    spine.stakeholders = sorted(stakeholder_map.values(), key=lambda s: s.name)
    spine.events.sort(key=lambda e: (e.timestamp or "9999", e.event_id))
    return spine
