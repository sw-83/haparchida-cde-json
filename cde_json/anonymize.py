# SPDX-License-Identifier: Apache-2.0
"""Deterministic salted pseudonymizer for safe academic & benchmark sharing (--anonymize)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from cde_json.models import ProjectSpine

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _pseudo(prefix: str, value: str, salt: str) -> str:
    if not value or not value.strip():
        return value
    digest = hashlib.sha256(f"{salt}:{value.strip().lower()}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


def _scrub_text(text: str, known_names: dict[str, str], salt: str) -> str:
    if not text:
        return text
    out = EMAIL_RE.sub(lambda m: _pseudo("EMAIL", m.group(0), salt), text)
    for raw_name, pseudo_name in sorted(known_names.items(), key=lambda kv: (-len(kv[0]), kv[0])):
        if raw_name and len(raw_name) >= 3:
            pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(raw_name) + r"(?![A-Za-z0-9_])")
            out = pat.sub(pseudo_name, out)
    return out


def _scrub_value(v: Any, known_names: dict[str, str], salt: str) -> Any:
    if isinstance(v, str):
        return _scrub_text(v, known_names, salt)
    if isinstance(v, dict):
        return _scrub_dict(v, known_names, salt)
    if isinstance(v, list):
        return [_scrub_value(item, known_names, salt) for item in v]
    return v


def _scrub_dict(d: dict[str, Any], known_names: dict[str, str], salt: str) -> dict[str, Any]:
    return {k: _scrub_value(v, known_names, salt) for k, v in d.items()}


def anonymize_spine(spine: ProjectSpine, salt: str) -> ProjectSpine:
    """Pseudonymize person names, emails, and organization labels deterministically across all fields.

    Raises ValueError without a salt: unsalted pseudonyms could be recomputed from a name list.
    """
    if not salt or not salt.strip():
        raise ValueError("--anonymize needs your own --anon-salt <secret>")
    known_names: dict[str, str] = {}

    def map_actor(val: str) -> str:
        if not val:
            return val
        key = val.strip()
        if key not in known_names:
            prefix = "USER" if "@" in key else "ACTOR"
            known_names[key] = _pseudo(prefix, key, salt)
        return known_names[key]

    def map_org(val: str) -> str:
        if not val:
            return val
        key = val.strip()
        if key not in known_names:
            known_names[key] = _pseudo("ORG", key, salt)
        return known_names[key]

    def map_contact(val: str) -> str:
        if not val:
            return val
        key = val.strip()
        if key not in known_names:
            known_names[key] = _pseudo("CONTACT", key, salt)
        return known_names[key]

    # Pass 1: register and replace structured actor/org/contact fields across the entire spine first,
    # so BCF authors, contacts, and event actors are known before scrubbing free-text fields in pass 2.
    for org in spine.stakeholders:
        # The ID is a plain hash of the name, so it must be keyed with the salt as well.
        org.org_id = _pseudo("ORG", org.org_id, salt)
        org.name = map_org(org.name)
        org.contacts = [map_contact(c) for c in org.contacts]

    for container in spine.containers:
        for rev in container.revisions:
            if rev.uploaded_by:
                rev.uploaded_by = map_actor(rev.uploaded_by)
            if rev.reviewed_by:
                rev.reviewed_by = map_actor(rev.reviewed_by)
            if rev.approved_by:
                rev.approved_by = map_actor(rev.approved_by)

    for issue in spine.bcf_issues:
        if issue.assigned_to:
            issue.assigned_to = map_actor(issue.assigned_to)
        if issue.creation_author:
            issue.creation_author = map_actor(issue.creation_author)
        for comment in issue.comments:
            if comment.get("author"):
                comment["author"] = map_actor(str(comment["author"]))

    for ev in spine.events:
        if ev.actor:
            ev.actor = map_actor(ev.actor)

    # Pass 2: scrub all free-text fields with the complete known_names table using word boundaries.
    for container in spine.containers:
        for rev in container.revisions:
            if rev.review_comments:
                rev.review_comments = _scrub_text(rev.review_comments, known_names, salt)
            if rev.unmapped_vendor_fields:
                rev.unmapped_vendor_fields = _scrub_dict(rev.unmapped_vendor_fields, known_names, salt)
        if container.unmapped_vendor_fields:
            container.unmapped_vendor_fields = _scrub_dict(container.unmapped_vendor_fields, known_names, salt)
        for disc in container.discrepancies:
            if isinstance(disc.cde_value, str):
                disc.cde_value = _scrub_text(disc.cde_value, known_names, salt)
            if isinstance(disc.other_value, str):
                disc.other_value = _scrub_text(disc.other_value, known_names, salt)
            disc.note = _scrub_text(disc.note, known_names, salt)

    for disc in spine.discrepancies:
        if isinstance(disc.cde_value, str):
            disc.cde_value = _scrub_text(disc.cde_value, known_names, salt)
        if isinstance(disc.other_value, str):
            disc.other_value = _scrub_text(disc.other_value, known_names, salt)
        disc.note = _scrub_text(disc.note, known_names, salt)

    for issue in spine.bcf_issues:
        issue.title = _scrub_text(issue.title, known_names, salt)
        issue.description = _scrub_text(issue.description, known_names, salt)
        for comment in issue.comments:
            if comment.get("comment"):
                comment["comment"] = _scrub_text(str(comment["comment"]), known_names, salt)

    for ev in spine.events:
        if ev.details:
            ev.details = _scrub_dict(ev.details, known_names, salt)

    spine.anonymized = True
    return spine
