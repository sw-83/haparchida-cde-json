# SPDX-License-Identifier: Apache-2.0
"""Core typed data models for `cde.project/1` with full field-level provenance."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

ISO19650_STATES = ("WIP", "Shared", "Published", "Archived", "Unknown")

_SLUG_UNSAFE = re.compile(r"[^\w.-]")
_SLUG_DOTS = re.compile(r"\.{2,}")


def safe_slug(project_id: str) -> str:
    """File-name slug for a project ID: letters, digits, `_`, `-`, `.` only.

    Path separators and other characters become `_`, runs of dots collapse to one,
    and leading/trailing dots are stripped, so the slug can never leave `--out`.
    Raises ValueError when nothing usable is left (e.g. `..`).
    """
    slug = _SLUG_UNSAFE.sub("_", str(project_id or "").strip().lower().replace(" ", "_"))
    slug = _SLUG_DOTS.sub(".", slug).strip(".")
    if not slug or not slug.strip("_-"):
        raise ValueError(f"--project-id {project_id!r} gives no usable file name; use letters, digits, '-', '_' or '.'")
    return slug


@dataclass
class ProvenanceValue:
    """Normalized value alongside raw source text and provenance metadata."""

    value: Any
    raw_value: Any = None
    source_adapter: str = ""
    cde_source_id: str = ""
    observed_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CdeSource:
    """Represents one ingested CDE platform, register export, or openCDE endpoint."""

    cde_source_id: str
    adapter: str
    vendor_profile: str = ""
    source_uri: str = ""
    active_phases: list[str] = field(default_factory=list)
    ingested_at: str = ""
    record_count: int = 0
    mapped_columns: list[str] = field(default_factory=list)
    unmapped_columns: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class StakeholderOrg:
    """Stakeholder organization mapped as data_provider / data_user across lifecycle phases (Hwang, 2024)."""

    org_id: str
    name: str
    discipline: str = ""
    roles: list[str] = field(default_factory=list)
    lifecycle_roles: dict[str, list[str]] = field(default_factory=dict)
    contacts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DiscrepancyFlag:
    """Explicit non-silent record of a metadata conflict or reconciliation ambiguity."""

    discrepancy_id: str
    type: str
    container_id: str
    field_name: str
    cde_value: Any
    other_value: Any
    other_source: str
    severity: str = "warning"
    resolution_status: str = "open"
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MetadataCorrection:
    """Provenance-tracked metadata enrichment/correction sourced from a sibling haparchida-* artifact."""

    field_name: str
    previous_value: Any
    corrected_value: Any
    source_converter: str
    source_artifact: str
    confidence: str = "high"
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RevisionRecord:
    """Immutable snapshot of a single container revision observed in a CDE."""

    revision_id: str
    container_id: str
    cde_source_id: str
    source_adapter: str
    filename: str = ""
    sha256: str = ""
    byte_size: int | None = None
    status: str = "Unknown"
    suitability: str = ""
    raw_status: str = ""
    phase: str = ""
    discipline: str = ""
    level: str = ""
    document_type: str = ""
    uploaded_at: str = ""
    reviewed_at: str = ""
    approved_at: str = ""
    uploaded_by: str = ""
    reviewed_by: str = ""
    approved_by: str = ""
    review_outcome: str = ""
    review_comments: str = ""
    source_document_id: str = ""
    provenance: dict[str, dict[str, Any]] = field(default_factory=dict)
    unmapped_vendor_fields: dict[str, Any] = field(default_factory=dict)
    linked_bcf_ids: list[str] = field(default_factory=list)
    linked_haparchida_artifacts: dict[str, str] = field(default_factory=dict)
    corrections: list[MetadataCorrection] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["corrections"] = [c.to_dict() for c in self.corrections]
        return data


@dataclass
class ContainerRecord:
    """Logical ISO 19650 Information Container aggregating all revisions across CDEs."""

    container_id: str
    title: str = ""
    discipline: str = ""
    document_type: str = ""
    level: str = ""
    current_phase: str = ""
    current_status: str = "Unknown"
    current_suitability: str = ""
    current_revision: str = ""
    current_sha256: str = ""
    cde_sources: list[str] = field(default_factory=list)
    migrated_from_ids: list[str] = field(default_factory=list)
    revisions: list[RevisionRecord] = field(default_factory=list)
    discrepancies: list[DiscrepancyFlag] = field(default_factory=list)
    corrections: list[MetadataCorrection] = field(default_factory=list)
    linked_haparchida_artifacts: dict[str, list[str]] = field(default_factory=dict)
    unmapped_vendor_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "container_id": self.container_id,
            "title": self.title,
            "discipline": self.discipline,
            "document_type": self.document_type,
            "level": self.level,
            "current_phase": self.current_phase,
            "current_status": self.current_status,
            "current_suitability": self.current_suitability,
            "current_revision": self.current_revision,
            "current_sha256": self.current_sha256,
            "cde_sources": self.cde_sources,
            "migrated_from_ids": self.migrated_from_ids,
            "revisions": [r.to_dict() for r in self.revisions],
            "discrepancies": [d.to_dict() for d in self.discrepancies],
            "corrections": [c.to_dict() for c in self.corrections],
            "linked_haparchida_artifacts": self.linked_haparchida_artifacts,
            "unmapped_vendor_fields": self.unmapped_vendor_fields,
        }


@dataclass
class BcfIssueRecord:
    """Normalized BCF issue record."""

    topic_guid: str
    title: str
    description: str = ""
    status: str = "Open"
    priority: str = ""
    topic_type: str = ""
    stage: str = ""
    assigned_to: str = ""
    creation_author: str = ""
    creation_date: str = ""
    modified_date: str = ""
    due_date: str = ""
    labels: list[str] = field(default_factory=list)
    affected_ifc_guids: list[str] = field(default_factory=list)
    linked_container_ids: list[str] = field(default_factory=list)
    comments: list[dict[str, Any]] = field(default_factory=list)
    cde_source_id: str = ""
    source_adapter: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class LifecycleEvent:
    """Immutable append-only lifecycle event stored in _history/events.jsonl & SQLite."""

    event_id: str
    event_type: str
    timestamp: str
    project_id: str
    container_id: str = ""
    revision_id: str = ""
    cde_source_id: str = ""
    actor: str = ""
    phase: str = ""
    from_state: str = ""
    to_state: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SemanticLink:
    """Typed link between containers, issues, stakeholders, or sibling haparchida-* artifacts."""

    source_id: str
    target_id: str
    relation: str
    source_type: str = "Container"
    target_type: str = "Container"
    provenance: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectSpine:
    """Top-level Canonical CDE Project Spine (`cde.project/1`)."""

    schema: str = "cde.project/1"
    project_id: str = "PRJ01"
    project_name: str = "Unnamed Project"
    lifecycle_framework: str = "ISO_19650"
    generated_at: str = ""
    anonymized: bool = False
    cde_sources: list[CdeSource] = field(default_factory=list)
    stakeholders: list[StakeholderOrg] = field(default_factory=list)
    containers: list[ContainerRecord] = field(default_factory=list)
    bcf_issues: list[BcfIssueRecord] = field(default_factory=list)
    semantic_links: list[SemanticLink] = field(default_factory=list)
    discrepancies: list[DiscrepancyFlag] = field(default_factory=list)
    events: list[LifecycleEvent] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "project_id": self.project_id,
            "project_name": self.project_name,
            "lifecycle_framework": self.lifecycle_framework,
            "generated_at": self.generated_at,
            "anonymized": self.anonymized,
            "cde_sources": [s.to_dict() for s in self.cde_sources],
            "stakeholders": [s.to_dict() for s in self.stakeholders],
            "containers": [c.to_dict() for c in self.containers],
            "bcf_issues": [b.to_dict() for b in self.bcf_issues],
            "semantic_links": [l.to_dict() for l in self.semantic_links],
            "discrepancies": [d.to_dict() for d in self.discrepancies],
            "events": [e.to_dict() for e in self.events],
            "warnings": self.warnings,
        }
