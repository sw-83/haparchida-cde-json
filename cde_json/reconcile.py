# SPDX-License-Identifier: Apache-2.0
"""3-tier multi-CDE handover reconciliation and lifecycle event synthesis (Oraskari et al., 2022; Hagedorn, 2023)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
from cde_json.normalize import stable_id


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


def reconcile_revisions(
    spine: ProjectSpine,
    revisions: list[RevisionRecord],
    explicit_id_map: dict[str, str] | None = None,
) -> ProjectSpine:
    """Group revisions into canonical containers across CDE migrations without overwriting history."""
    id_map = explicit_id_map or {}
    sha_to_canonical: dict[str, str] = {}
    containers_by_id: dict[str, ContainerRecord] = {c.container_id: c for c in spine.containers}

    # Dated revisions sort chronologically first; undated container observations sort before dated ones of the same ID
    ordered = sorted(
        revisions,
        key=lambda r: (0 if not r.uploaded_at else 1, r.uploaded_at, r.cde_source_id, r.container_id, r.revision_id),
    )

    for rev in ordered:
        raw_cid = rev.container_id
        canonical_id = id_map.get(raw_cid, raw_cid)
        migrated_from = ""

        # Tier 1: exact SHA-256 match reconciles renamed IDs across CDE handovers
        if rev.sha256 and rev.sha256 in sha_to_canonical:
            matched_cid = sha_to_canonical[rev.sha256]
            if matched_cid != canonical_id:
                migrated_from = canonical_id
                canonical_id = matched_cid
        elif raw_cid in id_map and id_map[raw_cid] != raw_cid:
            migrated_from = raw_cid

        if rev.sha256 and rev.sha256 not in sha_to_canonical:
            sha_to_canonical[rev.sha256] = canonical_id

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

    for container in sorted(containers_by_id.values(), key=lambda c: c.container_id):
        container.revisions.sort(
            key=lambda r: (0 if not r.uploaded_at else 1, r.uploaded_at, r.revision_id, r.cde_source_id)
        )
        prev_status = ""
        prev_rev_id = ""
        seen_rev_hashes: dict[str, tuple[str, str]] = {}

        rolling_phase = container.current_phase
        rolling_status = container.current_status
        rolling_suitability = container.current_suitability
        rolling_sha = container.current_sha256

        for idx, rev in enumerate(container.revisions):
            # Detect conflicting SHA-256 hashes claiming the exact same revision_id across CDEs
            if rev.sha256:
                if rev.revision_id in seen_rev_hashes:
                    prior_sha, prior_src = seen_rev_hashes[rev.revision_id]
                    if prior_sha != rev.sha256:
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
                    seen_rev_hashes[rev.revision_id] = (rev.sha256, rev.cde_source_id)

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
            if prev_rev_id and prev_rev_id != rev.revision_id:
                spine.semantic_links.append(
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
                spine.events.append(
                    LifecycleEvent(
                        event_id=stable_id("ev", spine.project_id, container.container_id, rev.revision_id, "status_changed", prev_status, rev.status),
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

            outcome_low = rev.review_outcome.lower()
            if "reject" in outcome_low or "abgelehnt" in outcome_low or "revision" in outcome_low:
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
            elif rev.status == "Published" or "approv" in outcome_low or "freigegeben" in outcome_low:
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
                rolling_status = rev.status
                prev_status = rev.status
            if rev.suitability:
                rolling_suitability = rev.suitability
            if rev.sha256:
                rolling_sha = rev.sha256
            prev_rev_id = rev.revision_id

        latest = container.revisions[-1]
        container.current_phase = rolling_phase
        container.current_status = rolling_status if rolling_status else latest.status
        container.current_suitability = rolling_suitability
        container.current_revision = latest.revision_id
        container.current_sha256 = rolling_sha

    for issue in spine.bcf_issues:
        spine.events.append(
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
            spine.events.append(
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
            spine.semantic_links.append(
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
            spine.semantic_links.append(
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
