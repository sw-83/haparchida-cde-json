# SPDX-License-Identifier: Apache-2.0
"""Shared normalization utilities: ISO 19650 status/suitability, dates, IDs, hashing."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Iterable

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

# "Not approved" or "to be approved" says nothing about being approved, and a "final draft" is a draft:
# these words are taken out before the rules above are read.
_STATUS_WORD = (
    r"(?:approved|published|released|final|shared|freigegeben|genehmigt|veröffentlicht|veroeffentlicht|abgestimmt|ausführungsreif|ausfuehrungsreif"
    r"|archived|archiviert|superseded|ersetzt|withdrawn|zurückgezogen)"
)
NOT_REACHED_RE = re.compile(
    _B_L + r"(?:(?:not|non|never|nicht|nie)[\s_-]+(?:(?:yet|been|fully|finally|noch|mehr|endgültig|final)[\s_-]+)*|(?:to|will|must|can|cannot|should)[\s_-]+(?:not[\s_-]+)?be[\s_-]+|un)"
    + _STATUS_WORD + _B_R
    + r"|" + _B_L + r"final(?=[\s_-]+(?:draft|review|coordination)" + _B_R + r")"
    + r"|" + _B_L + _STATUS_WORD + r"(?=[\s_-]+(?:werden|wird)" + _B_R + r")",
    re.I,
)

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

# A revision at the end of a file name: _P01, _C02.1, _RevB, _Index_c, _V2. Words such as "_Vorderansicht" are not one.
REVISION_SUFFIX_RE = re.compile(
    r"[_-](?:(?:rev|index)[_-]?(?P<named>\d+(?:\.\d+)*[a-z]?|[a-z]\d{0,3}(?:\.\d+)?)|v[_-]?(?P<version>\d+(?:\.\d+)*)|(?P<iso>[PC]\d{1,3}(?:\.\d{1,2})?))$",
    re.I,
)
_HASH_RE = re.compile(r"[0-9a-f]{32,128}", re.I)
_EMPTY_FILE_HASHES = {hashlib.new(name, b"").hexdigest() for name in ("md5", "sha1", "sha256", "sha512")}
_FRACTION_RE = re.compile(r"(\d{2}:\d{2}:\d{2})[.,]\d+")

ISO19650_ID_RE = re.compile(
    r"^(?P<project>[A-Z0-9]+)-(?P<org>[A-Z0-9]+)-(?P<vol>[A-Z0-9]+)-(?P<lvl>[A-Z0-9]+)-(?P<type>[A-Z0-9]+)-(?P<role>[A-Z0-9]+)-(?P<num>[A-Z0-9]+)$",
    re.I,
)

DATE_FORMATS = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d",
    "%d.%m.%Y %H:%M:%S",
    "%d.%m.%Y %H:%M",
    "%d.%m.%Y",
)
_SLASH_DATE_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
DAY_FIRST, MONTH_FIRST = "day_first", "month_first"


def slash_date_order(values: Iterable[Any]) -> str:
    """Whether a column writes 13/02/2026 or 02/13/2026: a day above 12 shows it. "" when nothing or both are shown."""
    shown = set()
    for value in values:
        m = _SLASH_DATE_RE.fullmatch(str(value or "").strip())
        if m and int(m.group(1)) > 12 >= int(m.group(2)):
            shown.add(DAY_FIRST)
        elif m and int(m.group(2)) > 12 >= int(m.group(1)):
            shown.add(MONTH_FIRST)
    return shown.pop() if len(shown) == 1 else ""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stable_id(prefix: str, *parts: Any) -> str:
    joined = "|".join("" if p is None else str(p) for p in parts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}_{digest}"


def text_of(value: Any) -> str:
    """The text of a table cell. Zero is a value; only None is empty."""
    return "" if value is None else str(value).strip()


def usable_hash(value: str | None) -> str:
    """The checksum if it can identify a file: not a placeholder ("n/a", only zeros) and not the hash of an empty file."""
    text = (value or "").strip().lower()
    if not _HASH_RE.fullmatch(text) or not text.strip("0") or text in _EMPTY_FILE_HASHES:
        return ""
    return text


def revision_from_filename(filename: str) -> str:
    """The revision at the end of a file name, or "" when the name has none."""
    m = REVISION_SUFFIX_RE.search(re.sub(r"\.[^.]+$", "", filename.strip()))
    return (m.group("named") or m.group("version") or m.group("iso")) if m else ""


ASSUMED_REVISION = "assumed_no_revision_given"


def assumed_revision(value: str, adapter: str, source_id: str, observed_at: str) -> dict[str, Any]:
    """Provenance of a revision label this converter made up, because the source names none."""
    return {"value": value, "raw_value": "", "source_adapter": adapter, "cde_source_id": source_id,
            "observed_at": observed_at, "note": ASSUMED_REVISION}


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
    # A state that the text denies is not given by another word or code either: "Approved - not published", "Not approved" with A1.
    # The "final" of "final draft" denies nothing.
    denied = " ".join(re.sub(r"^un", "", m.group(0), flags=re.I) for m in NOT_REACHED_RE.finditer(combined) if m.group(0).lower() != "final")
    denied_states = {state for pattern, (state, _) in rules if pattern.search(denied)}
    combined = NOT_REACHED_RE.sub(" ", combined)
    for pattern, (state, default_suit) in rules:
        if state not in denied_states and pattern.search(combined):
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


def normalize_timestamp(raw_value: Any, slash_order: str = "") -> tuple[str, str | None]:
    """Normalize diverse DE/EN/ISO timestamps to ISO-8601 UTC. Returns (iso_str, warning).

    `slash_order` says how dates such as 02/03/2026 are written (see `slash_date_order`). Without it, such a date
    stays empty: the wrong month would look like a fact.
    """
    if raw_value is None:
        return "", None
    if isinstance(raw_value, datetime):
        dt = raw_value if raw_value.tzinfo else raw_value.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), None
    text = str(raw_value).strip()
    if not text:
        return "", None
    slash = _SLASH_DATE_RE.fullmatch(text)
    if slash:
        first, second, year = (int(part) for part in slash.groups())
        order = slash_date_order([text]) or (DAY_FIRST if first == second else slash_order)
        if not order:
            return ("", f"unclear_day_month_order:{text}") if max(first, second) <= 12 else (text, f"unparsed_timestamp:{text}")
        day, month = (first, second) if order == DAY_FIRST else (second, first)
        try:
            return datetime(year, month, day).strftime("%Y-%m-%dT%H:%M:%SZ"), None
        except ValueError:
            return text, f"unparsed_timestamp:{text}"
    whole = _FRACTION_RE.sub(r"\1", text)      # fractions of a second are not kept
    for fmt in DATE_FORMATS:
        try:
            dt = datetime.strptime(whole, fmt)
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
        return REVISION_SUFFIX_RE.sub("", stem) or stem
    return "UNKNOWN-CONTAINER"


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
