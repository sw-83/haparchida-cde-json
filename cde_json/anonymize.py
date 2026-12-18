# SPDX-License-Identifier: Apache-2.0
"""Deterministic salted pseudonymizer for safe academic & benchmark sharing (--anonymize)."""

from __future__ import annotations

from dataclasses import fields, is_dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Callable

from cde_json.models import ProjectSpine
from cde_json.normalize import DISCIPLINE_ALIASES, NATIONAL_ANNEX_ROLE_TABLES

EMAIL_RE = re.compile(r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}")
_PSEUDONYM_RE = re.compile(r"(?:USER|ACTOR|ORG|CONTACT|EMAIL|DISC)_[0-9a-f]{8}")
_DISCIPLINES = {*DISCIPLINE_ALIASES.values(), *(v for table in NATIONAL_ANNEX_ROLE_TABLES.values() for v in table.values()), "UNASSIGNED"}
# Codes and states that some registers write into a person or firm column. Elsewhere in the text they are not a name.
_NOT_A_NAME = _DISCIPLINES | {"WIP", "Shared", "Published", "Archived", "Unknown"}

# Columns of a register that no profile maps, but whose heading says that a person, a firm or an address is in them.
_PERSON_COLUMN_RE = re.compile(
    r"leiter|bearbeiter|verfasser|ersteller|autor|author|owner|person|kontakt|contact|ansprech|prüfer|pruefer|reviewer|approver|checker"
    r"|planer\b|planer(?:in|name)|zeichner|firma|company|organi[sz]ation|originator|auftraggeber|auftragnehmer|bauherr|client|contractor"
    r"|user|nutzer|empfänger|empfaenger|recipient|sender|absender|telefon|phone|mobil|fax|adresse|address|e-?mail"
    r"|(?:created|checked|drawn|approved|reviewed|uploaded|issued|modified|assigned|sent)[ _-]*(?:by|to)\b|(?:gezeichnet|geprüft|geprueft|erstellt|freigegeben|hochgeladen)[ _-]*(?:von|durch)",
    re.I,
)
_FIRM_RE = re.compile(
    r"\b(?:gmbh|mbh|ag|kg|ohg|gbr|ug|se|ltd|inc|llc|plc|bv|sa|sarl|co|partner\w*|architek\w*|architect\w*|ingenieur\w*|engineer\w*|büro|buero|studio|office"
    r"|group|gruppe|consult\w*|planung\w*|planer|team|client|contractor|department|stadt|amt|university|universität)\b|architekturbüro|ingenieurbüro|planungsbüro",
    re.I,
)
_LEGAL_FORM_RE = re.compile(r"(?:[\s,]+(?:gmbh|mbh|ag|kg|ohg|gbr|ug|se|ltd\.?|inc\.?|llc|plc|&|co\.?))+\s*$", re.I)


def _pseudo(prefix: str, value: str, salt: str) -> str:
    if not value or not value.strip():
        return value
    digest = hashlib.sha256(f"{salt}:{value.strip().lower()}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}_{digest}"


def _short_forms(name: str) -> list[str]:
    """How a full name is also written: a person by the surname or first name, a firm without its legal form."""
    if "@" in name:
        return []
    if _FIRM_RE.search(name):
        short = _LEGAL_FORM_RE.sub("", name).strip()
        return [short] if len(short) >= 4 and short != name and not _FIRM_RE.fullmatch(short) else []
    words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", name)
    if not 2 <= len(words) <= 4 or any(ch.isdigit() for ch in name):
        return []
    return [w for w in words if len(w) >= 4 and w[0].isupper()]


def _pattern(names: list[str]) -> re.Pattern[str] | None:
    """One pattern for all names, longest first. A single word counts only in its own spelling: "Berg" is not "berg"."""
    parts = []
    for name in sorted(set(names), key=lambda n: (-len(n), n)):
        body = r"\s+".join(re.escape(w) for w in name.split())
        parts.append(f"(?i:{body})" if " " in name or "@" in name else body)
    return re.compile(r"(?<![^\W_])(?:" + "|".join(parts) + r")(?![^\W_])") if parts else None


def anonymize_with_scrubber(spine: ProjectSpine, salt: str) -> Callable[[Any], Any]:
    """Pseudonymize `spine` in place and return the function that does the same for other output data.

    Container, revision and issue IDs are kept, because they link the files to each other.
    Raises ValueError without a salt: unsalted pseudonyms could be recomputed from a name list.
    """
    if not salt or not salt.strip():
        raise ValueError("--anonymize needs your own --anon-salt <secret>")
    known_names: dict[str, str] = {}

    def register(prefix: str, value: Any) -> Any:
        if not isinstance(value, str) or not value.strip() or _PSEUDONYM_RE.fullmatch(value.strip()):
            return value
        key = value.strip()
        if key not in known_names:
            known_names[key] = _pseudo("USER" if prefix == "ACTOR" and "@" in key else prefix, key, salt)
        return known_names[key]

    # Pass 1: replace the fields that hold a person, a firm or a contact, and remember every name,
    # so all names are known before free text is scrubbed in pass 2.
    for org in spine.stakeholders:
        # The ID is a plain hash of the name, so it must be keyed with the salt as well.
        org.org_id = _pseudo("ORG", org.org_id, salt)
        org.name = register("ORG", org.name)
        org.contacts = [register("CONTACT", c) for c in org.contacts]

    def vendor_fields(columns: dict[str, Any]) -> dict[str, Any]:
        return {k: register("ACTOR", v) if not k.startswith("_") and _PERSON_COLUMN_RE.search(k) else v for k, v in columns.items()}

    def discipline(value: str) -> str:
        return value if not value or value in _DISCIPLINES else _pseudo("DISC", value, salt)

    for container in spine.containers:
        container.unmapped_vendor_fields = vendor_fields(container.unmapped_vendor_fields)
        container.discipline = discipline(container.discipline)
        for rev in container.revisions:
            rev.uploaded_by = register("ACTOR", rev.uploaded_by)
            rev.reviewed_by = register("ACTOR", rev.reviewed_by)
            rev.approved_by = register("ACTOR", rev.approved_by)
            rev.unmapped_vendor_fields = vendor_fields(rev.unmapped_vendor_fields)
            if discipline(rev.discipline) != rev.discipline:
                # some registers have the name of the planner in the discipline column
                source = rev.provenance.get("discipline") or {}
                raw = str(source.get("raw_value") or "")
                if " " in raw.strip() or _FIRM_RE.search(raw):
                    register("ORG", raw)
                rev.discipline = discipline(rev.discipline)
                if source:
                    rev.provenance["discipline"] = {**source, "value": rev.discipline, "raw_value": _pseudo("DISC", raw, salt)}
    for org in spine.stakeholders:
        org.discipline = discipline(org.discipline)

    for issue in spine.bcf_issues:
        issue.assigned_to = register("ACTOR", issue.assigned_to)
        issue.creation_author = register("ACTOR", issue.creation_author)
        issue.comments = [
            {k: register("ACTOR", v) if "author" in k.lower() else v for k, v in c.items()} if isinstance(c, dict) else c
            for c in issue.comments
        ]
    for ev in spine.events:
        ev.actor = register("ACTOR", ev.actor)

    # Pass 2: every remaining text, with word boundaries.
    spellings = {name: pseudonym for name, pseudonym in known_names.items() if len(name) >= 3 and name not in _NOT_A_NAME}
    for name, pseudonym in known_names.items():
        for short in _short_forms(name):
            spellings.setdefault(short, pseudonym)
    lookup = {" ".join(name.split()).lower(): pseudonym for name, pseudonym in spellings.items()}
    pattern = _pattern(list(spellings))
    ids = {c.container_id for c in spine.containers} | {m for c in spine.containers for m in c.migrated_from_ids}

    def scrub(value: Any) -> Any:
        if isinstance(value, str):
            if value in ids or value.rsplit("@", 1)[0] in ids:
                return value
            text = EMAIL_RE.sub(lambda m: lookup.get(m.group(0).lower()) or _pseudo("EMAIL", m.group(0), salt), value)
            return pattern.sub(lambda m: lookup[" ".join(m.group(0).split()).lower()], text) if pattern else text
        if isinstance(value, dict):
            return {k: scrub(v) for k, v in value.items()}
        if isinstance(value, list):
            return [scrub(v) for v in value]
        if is_dataclass(value) and not isinstance(value, type):
            for f in fields(value):
                setattr(value, f.name, scrub(getattr(value, f.name)))
        return value

    project = spine.project_id, spine.project_name
    scrub(spine)
    spine.project_id, spine.project_name = project        # given by the user for this output
    spine.anonymized = True
    return scrub


def anonymize_spine(spine: ProjectSpine, salt: str) -> ProjectSpine:
    """Pseudonymize person names, emails, and organization labels deterministically across all fields."""
    anonymize_with_scrubber(spine, salt)
    return spine


def refuse_mixed_output(out_dir: str | Path) -> None:
    """Raise ValueError when `out_dir` holds output with real names: a shared folder would still show them."""
    out = Path(out_dir)
    named = False
    for path in sorted(out.glob("*.cde.json")):
        try:
            named = named or json.loads(path.read_text(encoding="utf-8")).get("anonymized") is not True
        except (OSError, ValueError, AttributeError):
            named = True
    history = out / "_history" / "events.jsonl"
    if history.is_file() and not named:
        for line in history.read_text(encoding="utf-8").splitlines():
            actor = str(json.loads(line).get("actor") or "") if line.strip() else ""
            named = named or bool(actor and not _PSEUDONYM_RE.fullmatch(actor))
    if named:
        raise ValueError(f"--anonymize: {out.name} holds output that was written with real names; use a new --out folder")
