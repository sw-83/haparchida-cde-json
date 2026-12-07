# SPDX-License-Identifier: Apache-2.0
"""Declarative YAML-driven adapter for vendor CDE tabular registers (CSV, TSV, XLSX, JSON)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import yaml

from cde_json.models import CdeSource, RevisionRecord
from cde_json.normalize import (
    infer_discipline_from_container_id,
    normalize_container_id,
    normalize_discipline,
    normalize_iso19650_status,
    normalize_timestamp,
    utc_now_iso,
)

PROFILES_DIR = Path(__file__).resolve().parent.parent / "profiles"


def load_vendor_profile(profile_ref: str) -> dict[str, Any]:
    """Load a built-in profile by name or a custom YAML profile by path."""
    candidate = Path(profile_ref)
    if candidate.is_file():
        return yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
    builtin = PROFILES_DIR / f"{profile_ref}.yaml"
    if builtin.is_file():
        return yaml.safe_load(builtin.read_text(encoding="utf-8")) or {}
    raise FileNotFoundError(f"Unknown vendor profile: {profile_ref}")


def list_builtin_profiles() -> list[str]:
    return sorted(p.stem for p in PROFILES_DIR.glob("*.yaml"))


def _read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    raw_bytes = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw_bytes.decode("utf-8", errors="replace")

    sample = "\n".join(text.splitlines()[:10])
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    if sample.count("\t") > max(sample.count(";"), sample.count(",")):
        delimiter = "\t"

    reader = csv.DictReader(text.splitlines(), delimiter=delimiter)
    headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        cleaned = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else v) for k, v in raw_row.items()}
        if any(str(v or "").strip() for v in cleaned.values()):
            rows.append(cleaned)
    return headers, rows


def _read_xlsx_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    try:
        import openpyxl  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Reading .xlsx requires optional dependency 'openpyxl' (pip install .[xlsx])") from exc

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    first = next(rows_iter, None)
    if not first:
        wb.close()
        return [], []
    headers = [str(c).strip() if c is not None else "" for c in first]
    rows: list[dict[str, Any]] = []
    for values in rows_iter:
        row_dict = {
            headers[i]: (values[i].strip() if isinstance(values[i], str) else values[i])
            for i in range(min(len(headers), len(values)))
            if headers[i]
        }
        if any(v is not None and str(v).strip() for v in row_dict.values()):
            rows.append(row_dict)
    wb.close()
    return [h for h in headers if h], rows


def _read_json_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for key in ("records", "documents", "items", "rows", "containers"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError(f"JSON register must be a list of objects: {path}")
    headers_set: list[str] = []
    for item in data:
        if isinstance(item, dict):
            for k in item.keys():
                if k not in headers_set:
                    headers_set.append(str(k))
    return headers_set, [item for item in data if isinstance(item, dict)]


def ingest_tabular_register(
    path: str | Path,
    profile_name: str = "iso19650_generic",
    cde_source_id: str | None = None,
    observed_at: str | None = None,
) -> tuple[CdeSource, list[RevisionRecord], list[str]]:
    """Ingest CSV/TSV/XLSX/JSON CDE register with zero-drop column conservation."""
    file_path = Path(path)
    profile = load_vendor_profile(profile_name)
    source_id = cde_source_id or f"cde_{file_path.stem}"
    obs_ts = observed_at or utc_now_iso()

    suffix = file_path.suffix.lower()
    if suffix in (".csv", ".tsv"):
        headers, rows = _read_csv_rows(file_path)
    elif suffix in (".xlsx", ".xlsm"):
        headers, rows = _read_xlsx_rows(file_path)
    elif suffix == ".json":
        headers, rows = _read_json_rows(file_path)
    else:
        raise ValueError(f"Unsupported tabular register extension: {suffix}")

    col_spec: dict[str, list[str]] = profile.get("columns", {})
    status_map: dict[str, str] = profile.get("status_map", {})

    header_lookup = {h.lower(): h for h in headers}
    field_to_header: dict[str, str] = {}
    mapped_headers: set[str] = set()
    for canonical_field, aliases in col_spec.items():
        for alias in aliases:
            matched = header_lookup.get(alias.lower())
            if matched:
                field_to_header[canonical_field] = matched
                mapped_headers.add(matched)
                break

    unmapped_headers = [h for h in headers if h not in mapped_headers]
    revisions: list[RevisionRecord] = []
    warnings: list[str] = []
    phases_seen: set[str] = set()

    for idx, row in enumerate(rows, start=1):
        def get_raw(canonical: str) -> Any:
            hdr = field_to_header.get(canonical)
            return row.get(hdr, "") if hdr else ""

        filename = str(get_raw("filename") or "").strip()
        raw_cid = str(get_raw("container_id") or "").strip()
        container_id = normalize_container_id(raw_cid, filename)
        rev_id = str(get_raw("revision_id") or f"R{idx:02d}").strip()
        raw_status = str(get_raw("status") or "").strip()
        raw_suit = str(get_raw("suitability") or "").strip()
        norm_status, norm_suit = normalize_iso19650_status(raw_status, raw_suit, status_map)
        raw_disc = str(get_raw("discipline") or "").strip()
        norm_disc = normalize_discipline(raw_disc)
        disc_source = "tabular"
        if not norm_disc:
            inferred_disc = infer_discipline_from_container_id(container_id)
            if inferred_disc:
                norm_disc = inferred_disc
                disc_source = "inferred_from_iso19650_id"

        phase = str(get_raw("phase") or "").strip()
        if phase:
            phases_seen.add(phase)

        uploaded_at, w1 = normalize_timestamp(get_raw("uploaded_at"))
        reviewed_at, w2 = normalize_timestamp(get_raw("reviewed_at"))
        approved_at, w3 = normalize_timestamp(get_raw("approved_at"))
        for w in (w1, w2, w3):
            if w:
                warnings.append(f"{source_id}:row{idx}:{w}")

        unmapped_fields = {h: row.get(h) for h in unmapped_headers if row.get(h) not in (None, "")}
        provenance = {
            "status": {
                "value": norm_status,
                "raw_value": raw_status,
                "source_adapter": "tabular",
                "cde_source_id": source_id,
                "observed_at": obs_ts,
            },
            "container_id": {
                "value": container_id,
                "raw_value": raw_cid or filename,
                "source_adapter": "tabular",
                "cde_source_id": source_id,
                "observed_at": obs_ts,
            },
        }
        if norm_disc:
            provenance["discipline"] = {
                "value": norm_disc,
                "raw_value": raw_disc,
                "source_adapter": disc_source,
                "cde_source_id": source_id,
                "observed_at": obs_ts,
            }
        title = str(get_raw("title") or "").strip()
        if title:
            unmapped_fields.setdefault("_title_observed", title)

        revisions.append(
            RevisionRecord(
                revision_id=rev_id,
                container_id=container_id,
                cde_source_id=source_id,
                source_adapter="tabular",
                filename=filename,
                sha256=str(get_raw("sha256") or "").strip().lower(),
                status=norm_status,
                suitability=norm_suit,
                raw_status=raw_status,
                phase=phase,
                discipline=norm_disc,
                level=str(get_raw("level") or "").strip(),
                document_type=str(get_raw("document_type") or "").strip(),
                uploaded_at=uploaded_at,
                reviewed_at=reviewed_at,
                approved_at=approved_at,
                uploaded_by=str(get_raw("uploaded_by") or "").strip(),
                reviewed_by=str(get_raw("reviewed_by") or "").strip(),
                approved_by=str(get_raw("approved_by") or "").strip(),
                review_outcome=str(get_raw("review_outcome") or "").strip(),
                review_comments=str(get_raw("review_comments") or "").strip(),
                provenance=provenance,
                unmapped_vendor_fields=unmapped_fields,
            )
        )

    cde_source = CdeSource(
        cde_source_id=source_id,
        adapter="tabular",
        vendor_profile=profile.get("profile_id", profile_name),
        source_uri=file_path.name,
        active_phases=sorted(phases_seen),
        ingested_at=obs_ts,
        record_count=len(revisions),
        mapped_columns=sorted(mapped_headers),
        unmapped_columns=unmapped_headers,
    )
    return cde_source, revisions, warnings
