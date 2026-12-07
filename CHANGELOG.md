# Changelog

All notable changes to this project are documented in this file.

## Unreleased

### Added
- Zenodo DOI `10.5281/zenodo.24955181` (all versions) in `CITATION.cff` and as a badge in the README. Version 0.1.0 has the DOI `10.5281/zenodo.24955182`.

## 0.1.0 (2026-12-07)

First public release. It passes 7 end-to-end tests on synthetic CDE exports (vendor registers, ISO 19650 folders, BCF, openCDE and ICDD) with Python 3.13 on macOS. It has not been tested on Windows or Linux yet.

### Added
- Command-line interface `cde-json` (also `python -m cde_json`) with the subcommands `convert`, `history`, `profiles` and `mcp`.
- Inputs:
  - CSV, TSV, XLSX and JSON registers, mapped by YAML vendor profiles (`iso19650_generic`, `thinkproject_de`, `dalux_en`, `acc_bim360`, `aconex`, `sharepoint_register`). Columns a profile does not map are kept in `unmapped_vendor_fields{}`.
  - ISO 19650 folder trees, BCF-XML archives (`.bcf`, `.bcfzip`), ISO 21597 ICDD containers (`.icdd`) and buildingSMART openCDE Documents and BCF API snapshots.
- Canonical project JSON (`cde.project/1`) with its JSON Schema, a runtime manifest (`00_project_manifest.json`), a Markdown project overview, a compact Digital Building Logbook summary (`<slug>.dna.json`) and RAG chunks (`<slug>.chunks.jsonl`).
- ISO 19650 status and suitability normalization for German and English values; the original value stays in `raw_status`.
- Lifecycle history: an append-only event ledger (`_history/events.jsonl`) with a SQLite index, and reconciliation of containers across CDE handovers (a known `sha256` wins, then the mapping file `--id-map`, then the ID as written).
- Delivery controlling with YAML phase-gate templates (`hoai_lp1_lp9`, `iso19650_gates`, `dbl_handover`), bottleneck and revision-churn KPIs, and a stakeholder matrix (`monitoring/`).
- Plain-file graph (`_library/catalog.jsonl`, `nodes.csv`, `edges.csv`).
- Optional JSON-LD export for ISO 21597 ICDD (`--profile jsonld-icdd`).
- Deterministic salted pseudonymization (`--anonymize`, `--anon-salt`) of person names, e-mail addresses and organizations.
- Optional local read-only stdio MCP server (`mcp`, extra `.[mcp]`).
- Experimental cross-linking with other `haparchida-*` outputs (`--link-workspace`). In this release it recognizes only the synthetic sibling outputs of the tests.
- Benchmark script (`benchmarks/run_benchmarks.py`): openCDE conformance and synthetic scale runs.
- Synthetic example output bundle (`examples/synthetic_civic_project/`).
- Documentation: `docs/how-it-works.md` with flowcharts and a one-page overview picture (`docs/overview.svg`, `docs/overview.png`).
