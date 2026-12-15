# SPDX-License-Identifier: Apache-2.0
"""BCF-XML (2.0, 2.1 & 3.0) parser for .bcf / .bcfzip archives."""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from cde_json.models import BcfIssueRecord, CdeSource
from cde_json.normalize import normalize_timestamp, utc_now_iso


def _local(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _child_text(elem: ET.Element | None, name: str) -> str:
    if elem is None:
        return ""
    for ch in elem:
        if _local(ch.tag) == name:
            return (ch.text or "").strip()
    return ""


def ingest_bcf_xml(
    path: str | Path,
    cde_source_id: str | None = None,
    observed_at: str | None = None,
) -> tuple[CdeSource, list[BcfIssueRecord], list[str]]:
    """Parse a .bcf / .bcfzip archive into normalized BcfIssueRecord items."""
    file_path = Path(path)
    source_id = cde_source_id or f"bcf_{file_path.stem}"
    obs_ts = observed_at or utc_now_iso()
    issues: list[BcfIssueRecord] = []
    warnings: list[str] = []

    with zipfile.ZipFile(file_path, "r") as zf:
        names = zf.namelist()
        markup_files = sorted(n for n in names if n.lower().endswith("markup.bcf"))
        viewpoint_files = [n for n in names if n.lower().endswith(".bcfv")]

        topic_ifc_guids: dict[str, set[str]] = {}
        for vp_name in viewpoint_files:
            topic_dir = vp_name.split("/")[0] if "/" in vp_name else ""
            try:
                root = ET.fromstring(zf.read(vp_name))
            except ET.ParseError as exc:
                warnings.append(f"{source_id}:{vp_name}:xml_parse_error:{exc}")
                continue
            guids = topic_ifc_guids.setdefault(topic_dir, set())
            selected: set[str] = set()
            colored: set[str] = set()
            for elem in root.iter():
                tag = _local(elem.tag)
                if tag == "Selection":
                    for ch in elem.iter():
                        if _local(ch.tag) == "Component":
                            guid = ch.attrib.get("IfcGuid", "").strip()
                            if guid:
                                selected.add(guid)
                elif tag == "Coloring":
                    for ch in elem.iter():
                        if _local(ch.tag) == "Component":
                            guid = ch.attrib.get("IfcGuid", "").strip()
                            if guid:
                                colored.add(guid)
                elif tag == "Components":
                    # BCF 2.0 has no <Selection>: the components sit directly here, with Selected and Color attributes.
                    for ch in elem:
                        guid = ch.attrib.get("IfcGuid", "").strip()
                        if _local(ch.tag) != "Component" or not guid:
                            continue
                        if ch.attrib.get("Selected", "").strip().lower() in ("true", "1"):
                            selected.add(guid)
                        elif ch.attrib.get("Color", "").strip():
                            colored.add(guid)
            # Only use Selection (or Coloring if no Selection) — never Visibility/Exceptions (hidden context elements).
            guids.update(selected or colored)

        for mk_name in markup_files:
            topic_dir = mk_name.split("/")[0] if "/" in mk_name else ""
            try:
                root = ET.fromstring(zf.read(mk_name))
            except ET.ParseError as exc:
                warnings.append(f"{source_id}:{mk_name}:xml_parse_error:{exc}")
                continue

            topic_elem = None
            for ch in root:
                if _local(ch.tag) == "Topic":
                    topic_elem = ch
                    break
            if topic_elem is None:
                continue

            guid = topic_elem.attrib.get("Guid", topic_dir).strip()
            topic_type = topic_elem.attrib.get("TopicType", "").strip()
            status = topic_elem.attrib.get("TopicStatus", "Open").strip() or "Open"
            title = _child_text(topic_elem, "Title")
            description = _child_text(topic_elem, "Description")
            priority = _child_text(topic_elem, "Priority")
            stage = _child_text(topic_elem, "Stage")
            assigned_to = _child_text(topic_elem, "AssignedTo")
            author = _child_text(topic_elem, "CreationAuthor")
            created, _ = normalize_timestamp(_child_text(topic_elem, "CreationDate"))
            modified, _ = normalize_timestamp(_child_text(topic_elem, "ModifiedDate"))
            due, _ = normalize_timestamp(_child_text(topic_elem, "DueDate"))

            labels: list[str] = []
            linked_containers: list[str] = []
            for ch in topic_elem:
                lname = _local(ch.tag)
                if lname == "Labels" and (ch.text or "").strip():
                    labels.append((ch.text or "").strip())
                elif lname == "DocumentReferences":
                    for ref in ch:
                        doc_ref = _child_text(ref, "DocumentGuid") or _child_text(ref, "Url") or _child_text(ref, "Description")
                        if doc_ref:
                            linked_containers.append(doc_ref)
                elif lname == "DocumentReference":
                    # BCF 2.1: the Guid attribute names the reference itself, not the document, so the referenced
                    # file comes first (its base name is resolved to a container in reconcile_revisions)
                    referenced = _child_text(ch, "ReferencedDocument").replace("\\", "/").rsplit("/", 1)[-1]
                    doc_ref = referenced or _child_text(ch, "Description") or ch.attrib.get("Guid", "").strip()
                    if doc_ref:
                        linked_containers.append(doc_ref)

            comments: list[dict[str, str]] = []
            for elem in root.iter():
                if _local(elem.tag) == "Comment":
                    c_text = _child_text(elem, "Comment")
                    c_author = _child_text(elem, "Author")
                    c_date, _ = normalize_timestamp(_child_text(elem, "Date"))
                    if c_text or c_author:
                        comments.append({"author": c_author, "date": c_date, "comment": c_text})

            issues.append(
                BcfIssueRecord(
                    topic_guid=guid,
                    title=title,
                    description=description,
                    status=status,
                    priority=priority,
                    topic_type=topic_type,
                    stage=stage,
                    assigned_to=assigned_to,
                    creation_author=author,
                    creation_date=created,
                    modified_date=modified,
                    due_date=due,
                    labels=sorted(set(labels)),
                    affected_ifc_guids=sorted(topic_ifc_guids.get(topic_dir, set())),
                    linked_container_ids=sorted(set(linked_containers)),
                    comments=comments,
                    cde_source_id=source_id,
                    source_adapter="bcf_xml",
                )
            )

    cde_source = CdeSource(
        cde_source_id=source_id,
        adapter="bcf_xml",
        vendor_profile="buildingSMART_BCF_XML",
        source_uri=file_path.name,
        ingested_at=obs_ts,
        record_count=len(issues),
    )
    return cde_source, issues, warnings
