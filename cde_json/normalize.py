# SPDX-License-Identifier: Apache-2.0
"""Shared normalization utilities: ISO 19650 status/suitability, dates, IDs, hashing."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any

# Non-alphanumeric boundaries (?<![A-Za-z0-9])...(?![A-Za-z0-9]) ensure underscored folder/status tokens
# such as `03_Published`, `01_WIP`, `S3_Shared` match cleanly (raw_status is ALWAYS preserved separately).
_B_L = r"(?<![A-Za-z0-9])"
_B_R = r"(?![A-Za-z0-9])"

STATUS_RULES: list[tuple[re.Pattern[str], tuple[str, str]]] = [
    (re.compile(_B_L + r"(archived|archiviert|superseded|ersetzt|ungültig|ungueltig|obsolete|abgelegt|withdrawn|zurückgezogen)" + _B_R, re.I), ("Archived", "")),
    (re.compile(_B_L + r"(published|freigegeben|genehmigt|ausführungsreif|ausfuehrungsreif|approved|final|veröffentlicht|veroeffentlicht)" + _B_R, re.I), ("Published", "")),
    (re.compile(_B_L + r"(a[1-9]|b[1-9]|cr)" + _B_R, re.I), ("Published", "")),
    (re.compile(_B_L + r"(shared|geteilt|zur\s+prüfung|zur\s+pruefung|in\s+prüfung|in\s+pruefung|review|coordination|koordination|abgestimmt|s[1-7])" + _B_R, re.I), ("Shared", "")),
    (re.compile(_B_L + r"(wip|work\s+in\s+progress|in\s+bearbeitung|vorabzug|draft|s0)" + _B_R, re.I), ("WIP", "S0")),
]

# Stricter status matcher for directory paths so folder names like `A1_Building`, `S1_South`, or `C01_Core`
# are never misclassified as ISO 19650 suitability/status states.
FOLDER_STATUS_RULES: list[tuple[re.Pattern[str], tuple[str, str]]] = [
    (re.compile(_B_L + r"(archived|archiviert|superseded|ersetzt|obsolete|abgelegt)" + _B_R, re.I), ("Archived", "")),
    (re.compile(_B_L + r"(published|freigegeben|genehmigt|approved|veröffentlicht|veroeffentlicht)" + _B_R, re.I), ("Published", "")),
    (re.compile(_B_L + r"(shared|geteilt|zur\s+prüfung|zur\s+pruefung|in\s+prüfung|in\s+pruefung|coordination|koordination)" + _B_R, re.I), ("Shared", "")),
    (re.compile(_B_L + r"(wip|work\s+in\s+progress|in\s+bearbeitung|vorabzug|draft)" + _B_R, re.I), ("WIP", "S0")),
]

SUITABILITY_RE = re.compile(_B_L + r"(S[0-7]|A[1-9]|B[1-9]|CR)" + _B_R, re.I)

DISCIPLINE_ALIASES: dict[str, str] = {
    "architektur": "ARC",
    "architecture": "ARC",
    "arc": "ARC",
    "a": "ARC",
    "tragwerk": "STR",
    "tragwerksplanung": "STR",
    "statik": "STR",
    "structural": "STR",
    "str": "STR",
    "s": "STR",
    "tga": "MEP",
    "hls": "MEP",
    "elt": "MEP",
    "mep": "MEP",
    "haustechnik": "MEP",
    "m": "MEP",
    "e": "MEP",
    "p": "MEP",
    "h": "MEP",
    "brandschutz": "FIR",
    "fire": "FIR",
    "firesafety": "FIR",
    "fir": "FIR",
    "bauphysik": "PHY",
    "landschaft": "LAN",
    "landscape": "LAN",
    "lan": "LAN",
    "l": "LAN",
    "civil": "CIV",
    "civ": "CIV",
    "c": "CIV",
    "fassade": "FAC",
    "facade": "FAC",
    "bim": "BIM",
    "pm": "PM",
    "projektsteuerung": "PM",
}

ISO19650_ID_RE = re.compile(
    r"^(?P<project>[A-Z0-9]+)-(?P<org>[A-Z0-9]+)-(?P<vol>[A-Z0-9]+)-(?P<lvl>[A-Z0-9]+)-(?P<type>[A-Z0-9]+)-(?P<role>[A-Z0-9]+)-(?P<num>[A-Z0-9]+)$",
    re.I,
)

DATE_FORMATS = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
    "%d/%m/%Y",
    "%m/%d/%Y",
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stable_id(prefix: str, *parts: Any) -> str:
    joined = "|".join("" if p is None else str(p) for p in parts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def normalize_iso19650_status(
    raw_status: str | None,
    raw_suitability: str | None = None,
    custom_map: dict[str, str] | None = None,
    *,
    from_folder: bool = False,
) -> tuple[str, str]:
    """Return (iso19650_state, suitability_code) without mutating raw values."""
    text = (raw_status or "").strip()
    suit_text = (raw_suitability or "").strip()

    suit = ""
    if not from_folder:
        for candidate in (suit_text, text):
            m = SUITABILITY_RE.search(candidate)
            if m:
                suit = m.group(1).upper()
                break
    elif suit_text:
        m = SUITABILITY_RE.search(suit_text)
        if m:
            suit = m.group(1).upper()

    if custom_map and text:
        for key, mapped in custom_map.items():
            if text.lower() == key.lower():
                return mapped, suit

    combined = f"{text} {suit_text}".strip()
    if not combined:
        return "Unknown", suit

    rules = FOLDER_STATUS_RULES if from_folder else STATUS_RULES
    for pattern, (state, default_suit) in rules:
        if pattern.search(combined):
            if from_folder and not suit:
                # Preserve explicit suitability only when paired with a status keyword in the folder path (e.g. `02_Shared_S3`)
                m = SUITABILITY_RE.search(text)
                if m:
                    suit = m.group(1).upper()
            return state, (suit or default_suit)

    return "Unknown", suit


def normalize_discipline(raw_discipline: str | None) -> str:
    if not raw_discipline:
        return ""
    cleaned = raw_discipline.strip()
    key = re.sub(r"[^a-zA-Z0-9]+", "", cleaned).lower()
    if not key:
        return ""
    return DISCIPLINE_ALIASES.get(key, cleaned.upper()[:8])


NATIONAL_ANNEX_ROLE_TABLES: dict[str, dict[str, str]] = {
    "generic": {
        "a": "ARC", "s": "STR", "m": "MEP", "e": "ELT", "p": "MEP", "h": "MEP", "c": "CIV", "l": "LAN",
    },
    "uk_na_2018": {
        "a": "ARC", "b": "SUR", "c": "CIV", "d": "CIV", "e": "ELT", "f": "FM", "g": "SUR",
        "h": "MEP", "i": "INT", "l": "LAN", "m": "MEP", "p": "MEP", "s": "STR", "z": "GEN",
    },
    "de_din_spec_91391": {
        "a": "ARC", "s": "STR", "t": "MEP", "h": "MEP", "e": "ELT", "p": "MEP", "f": "FIR",
        "b": "PHY", "c": "CIV", "l": "LAN", "i": "INT", "g": "SUR", "m": "FM", "z": "GEN",
    },
    "at_oenorm_a6241": {
        "a": "ARC", "s": "STR", "t": "MEP", "h": "MEP", "e": "ELT", "p": "MEP", "b": "FIR",
        "c": "CIV", "l": "LAN", "v": "SUR", "f": "FM", "z": "GEN",
    },
    "ch_sia_2051": {
        "a": "ARC", "b": "STR", "h": "MEP", "l": "MEP", "k": "MEP", "s": "MEP", "e": "ELT",
        "g": "MEP", "f": "FIR", "p": "PHY", "c": "CIV", "u": "LAN", "i": "INT", "v": "SUR", "m": "FM", "z": "GEN",
    },
    "fr_xp_p07_150": {
        "arc": "ARC", "str": "STR", "cvc": "MEP", "ele": "ELT", "plo": "MEP", "ssi": "FIR",
        "thm": "PHY", "vrd": "CIV", "pay": "LAN", "fac": "FAC", "int": "INT", "geo": "SUR",
        "exp": "FM", "bim": "BIM", "gen": "GEN",
        "a": "ARC", "s": "STR", "m": "MEP", "e": "ELT", "p": "MEP", "c": "CIV", "l": "LAN",
    },
    "nl_ils": {
        "a": "ARC", "c": "STR", "w": "MEP", "e": "ELT", "s": "MEP", "b": "FIR",
        "f": "PHY", "g": "CIV", "l": "LAN", "i": "INT", "m": "FM", "z": "GEN",
    },
}


def infer_discipline_from_container_id(
    container_id: str | None,
    *,
    national_annex: str = "generic",
    role_overrides: dict[str, str] | None = None,
) -> str:
    """Infer canonical discipline code from an ISO 19650 7-part container ID using a National Annex pack."""
    if not container_id:
        return ""
    m = ISO19650_ID_RE.match(container_id.strip())
    if not m:
        return ""
    role_tok = m.group("role").lower()
    org_tok = m.group("org").lower()
    if role_overrides:
        ov = {k.lower(): v for k, v in role_overrides.items()}
        if role_tok in ov:
            return ov[role_tok]
    annex_map = NATIONAL_ANNEX_ROLE_TABLES.get(national_annex, NATIONAL_ANNEX_ROLE_TABLES["generic"])
    if role_tok in annex_map:
        return annex_map[role_tok]
    for token in (role_tok, org_tok):
        if token in DISCIPLINE_ALIASES:
            return DISCIPLINE_ALIASES[token]
    return ""


def normalize_timestamp(raw_value: Any) -> tuple[str, str | None]:
    """Normalize diverse DE/EN/ISO timestamps to ISO-8601 UTC. Returns (iso_str, warning)."""
    if raw_value is None:
        return "", None
    if isinstance(raw_value, datetime):
        dt = raw_value if raw_value.tzinfo else raw_value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None
    text = str(raw_value).strip()
    if not text:
        return "", None
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                # Only warn when a clock time is present without a timezone offset; pure calendar dates have no TZ ambiguity.
                warn = f"naive_timestamp_assumed_utc:{text}" if "%H" in fmt else None
                return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), warn
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None
        except ValueError:
            continue
    return text, f"unparsed_timestamp:{text}"


def normalize_container_id(raw_id: str | None, filename: str = "") -> str:
    """Derive a stable logical container ID, stripping trailing revision suffixes when inferred from filenames."""
    if raw_id and str(raw_id).strip():
        return str(raw_id).strip()
    if filename:
        stem = re.sub(r"\.[^.]+$", "", filename.strip())
        if ISO19650_ID_RE.match(stem):
            return stem
        stem = re.sub(r"([_-](?:rev|index|v)[_-]?[0-9a-zA-Z.]+|[_-][PC]\d{1,3}(?:\.\d{1,2})?)$", "", stem, flags=re.I)
        return stem
    return "UNKNOWN-CONTAINER"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
