# Changelog

All notable changes to this project are documented in this file.

## Unreleased

## 0.2.0 (2026-12-15)

### Changes that can affect you
- `--anonymize` now needs your own `--anon-salt`. Before, a built-in public salt was used, so pseudonyms could be tested against a list of names. Organization IDs are now salted too.
- The default `--phase-template` is the neutral `iso19650_gates`; pass `hoai_lp1_lp9` for the old default.
- Phase gates need complete delivery: `PASS`, or `WARN_PARTIAL` with a readiness ratio. Before, one container was enough. Archived containers no longer count as `Published`.
- All inputs are checked before the first file is written; a wrong path (also for `--link-workspace`), project ID or plan gives one `error:` line and exit code 2.
- IDs of status-change events now include their source. If you continue a `_history/` folder from 0.1.0, these events are added once more under the new IDs; start a new output folder to avoid this.

### Added
- `<slug>.card.json` (`haparchida.card/1`) for `haparchida-aec-orchestrator`: containers, revisions and BCF issues with their evidence. The card format is defined by a pinned, byte-identical copy of the contract kit from `haparchida-aec-orchestrator`.
- `--context <registry.json>`: reads the orchestrator's registry and adds `context_fills` and `cross_checks`; observed values are never changed.
- `--midp <plan>`: checks the containers against an MIDP/TIDP delivery plan (YAML or CSV) and writes `monitoring/midp_5c_report.json` and `.md`.
- `--generated-at` and `SOURCE_DATE_EPOCH` for repeatable output, and a `producer` record in the manifest and the project JSON.
- Phase templates `riba_2020`, `sia_112`, `lm_vm_2023` and `eu_dbl_lifecycle`; seven role-code packs (`generic`, `uk_na_2018`, `de_din_spec_91391`, `at_oenorm_a6241`, `ch_sia_2051`, `fr_xp_p07_150`, `nl_ils`).
- `docs/test-results.md` (a recorded run on the open Duplex Apartment and Schependomlaan data), `docs/standards-and-testing.md` (what is and is not tested) and `docs/reference.md`.

### Changed
- BCF issue records stay separate by source: when the same topic comes from two sources, each record is kept and names its source in the chunks, the graph (`SAME_TOPIC` edges) and the overview. KPIs count each topic once.
- `--link-workspace` (experimental) reads the real output formats of the sibling converters. A title-block status is compared with the register revision the drawing belongs to, not with the latest one.
- The schema `$id` points to the real file on GitHub.
- The README has the same shape as in the other `haparchida-*` repositories.

### Fixed
- Status and revisions: `B1`–`B9` and `CR` are recognized; `C01` is no longer read as `Published`; folder names such as `A1_Building` are no longer read as a status; revisions sort naturally (`P02 < P10 < C01`); "Approved - no revision needed" is no longer a rejection; timestamps without a time zone are flagged.
- BCF: affected elements come from the selected components (`<Selection>` in BCF 2.1 and 3.0, `Selected="true"` in BCF 2.0), not from the visibility exceptions; `DocumentReference` uses the referenced file name; a topic from several sources gives one event per change.
- ICDD: payload hashes use the full path in the archive, link directions are kept, and a damaged `index.rdf` gives a warning instead of stopping the run.
- Pseudonymization runs in two passes with word boundaries, so a short name no longer changes longer words.
- Reconciliation: two container IDs with the same SHA-256 in one register stay two containers; the `SUPERSEDES` chain follows the order in which revisions first appear; `status_changed` events of two sources have different IDs.
- E-mail notes: linked by subject when they have no attachment, names with brackets are kept whole, and `---` inside a front-matter value no longer ends the front matter.
- cde-json's own `catalog.jsonl` is no longer read as pdf-markdown output, and large JSON files in the workspace are only read when they are in a known format.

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
