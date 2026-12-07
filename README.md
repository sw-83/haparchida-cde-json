# `haparchida-cde-json` — Universal CDE Metadata-to-JSON Converter & Building Lifecycle Spine

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24955181.svg)](https://doi.org/10.5281/zenodo.24955181)

An **Apache-2.0**, local-first, zero-database Python converter that transforms heterogeneous **Common Data Environment (CDE)** metadata exports, ISO 19650 folder registers, **BCF-XML** issue archives, **ISO 21597 ICDD** containers, and **buildingSMART openCDE** snapshots into a unified, AI-readable **Canonical Project JSON (`cde.project/1`)**, append-only lifecycle history, semantic graph, and project-management monitoring dashboard.

> **Status: version 0.1.0 (early release).** Developed with AI assistance. It passes 7 end-to-end tests on synthetic CDE exports (registers, folders, BCF, openCDE and ICDD) with Python 3.13 on macOS. Windows and Linux have not been tested yet. Licensed under **Apache-2.0** (see [LICENSE](./LICENSE) and [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).  
> **Standards:** ISO 19650-1/-4, DIN SPEC 91391-1/-2, buildingSMART openCDE and BCF, ISO 21597 (ICDD), EN 17412 / ISO 7817 (LOIN). See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).

---

## Overview

A one-page picture of how it works ([SVG](docs/overview.svg), [PNG](docs/overview.png)) and flowcharts of the steps are in [docs/how-it-works.md](docs/how-it-works.md).

### Role in the `haparchida-*` Series

`haparchida-cde-json` is an **independent, standalone repository**. It is designed as the project-information spine of the `haparchida-*` series:
- **`haparchida-ifc-json`** — BIM/IFC models: `GlobalId`s, storeys and manifests.
- **`haparchida-vectorpdf-json`** — drawing title blocks (`Plankopf`) and revision indexes (`Änderungsindex`).
- **`haparchida-pdf-markdown`** — permits, specifications and DIN/ISO standard references.
- **`haparchida-outlook-markdown`** — project correspondence and decision rationale.

In version 0.1.0, linking to these outputs (`--link-workspace`) is **experimental**: it is tested only on the synthetic sibling outputs in `tests/fixtures/make_synthetic_cde.py`, and real outputs of the other converters do not match yet. Reliable cross-linking is planned in a separate repository, `haparchida-aec-orchestrator` (not yet released).

### Key Features

1. **Multi-Format CDE Ingestion + Native `openCDE` Benchmark Target:**
   - **Native `buildingSMART openCDE`** Documents API & BCF API snapshot adapter (primary conformance benchmark).
   - **Declarative YAML Vendor Profiles** (`thinkproject_de`, `dalux_en`, `acc_bim360`, `aconex`, `sharepoint_register`, `iso19650_generic`) for CSV/TSV/XLSX/JSON *Planlisten* with **zero-drop column conservation** (`unmapped_vendor_fields{}`).
   - **ISO 19650 Folder Scanner**, **BCF-XML (`.bcf`/`.bcfzip`)**, and **ISO 21597 ICDD (`.icdd`)** readers.
2. **ISO 19650 Core + Multi-CDE Handover Reconciliation:**
   - Normalizes localized DE/EN statuses into canonical ISO 19650 states (`WIP`, `Shared`, `Published`, `Archived`) while preserving `raw_status` and full source provenance.
   - Maintains an immutable append-only `_history/events.jsonl` ledger + reproducible SQLite index (`_history/cde_history.db`) and reconciles containers across CDE migrations (a `sha256` already seen under another ID wins, then the mapping YAML, then the container ID as written).
3. **Cross-`haparchida` Metadata Matching, Verification & Correction (`--link-workspace`, experimental):**
   - Consumes sibling converter manifests to enrich missing fields (e.g., discipline, level, revision) with `source: "sibling_corrected"` provenance while flagging conflicts (e.g., register says `Published` while drawing `Plankopf` says `Vorabzug`) without silent overwrites. Tested on synthetic sibling outputs only (see above).
4. **Lifecycle Monitoring, Delivery Controlling & DBL Handover:**
   - Pluggable YAML phase-gate templates (`hoai_lp1_lp9`, `iso19650_gates`, `dbl_handover`), approval bottleneck & rejection-churn KPIs, Stakeholder `data_provider` / `data_user` matrix, compact DBL **`project_dna.json`**, RAG `.chunks.jsonl`, optional **`--profile jsonld-icdd`**, and optional local read-only **MCP server**.

---

## Package Structure

```text
haparchida-cde-json/
├── README.md
├── LICENSE                       # Apache License, Version 2.0
├── THIRD_PARTY_NOTICES.md        # Dependency and standard attributions
├── CITATION.cff                  # Citation metadata (CFF 1.2.0)
├── CHANGELOG.md                  # Version history
├── SECURITY.md                   # Local-first, read-only and anonymization notes
├── .env.example                  # Empty placeholder for the optional openCDE token
├── pyproject.toml                # Package metadata (Apache-2.0, core dependency: PyYAML)
├── benchmarks/
│   ├── run_benchmarks.py         # openCDE conformance and synthetic scale benchmark
│   └── BENCHMARK_REPORT.md
├── docs/
│   ├── how-it-works.md           # Flowcharts: steps in order, reconciliation, history ledger
│   ├── overview.svg              # One-page overview picture (vector)
│   └── overview.png              # The same overview as a raster image
├── cde_json/
│   ├── cli.py                    # Command-line interface (`convert`, `history`, `profiles`, `mcp`)
│   ├── pipeline.py               # End-to-end orchestration
│   ├── models.py                 # Typed data models for `cde.project/1` with field-level provenance
│   ├── normalize.py              # ISO 19650 status/suitability, dates, IDs, hashing
│   ├── reconcile.py              # Multi-CDE handover reconciliation (hash, mapping file, ID) and lifecycle events
│   ├── ledger.py                 # Append-only event ledger and SQLite index
│   ├── federate.py               # Cross-haparchida matching (`--link-workspace`, experimental)
│   ├── controlling.py            # Phase-gate delivery controlling and bottleneck KPIs
│   ├── graph.py                  # Plain-file graph (`_library/`) and stakeholder matrix
│   ├── render.py                 # Manifest, project JSON, DNA, overview and chunk writers
│   ├── anonymize.py              # Deterministic salted pseudonymizer (`--anonymize`)
│   ├── mcp_server.py             # Optional local read-only stdio MCP server
│   ├── adapters/                 # Tabular registers, ISO 19650 folders, BCF-XML, openCDE, ICDD
│   ├── exporters/                # Optional JSON-LD / ISO 21597 ICDD export
│   ├── profiles/                 # YAML vendor profiles
│   ├── templates/                # YAML phase-gate templates
│   └── schemas/                  # `cde_project_v1.schema.json`
├── examples/
│   └── synthetic_civic_project/  # Complete synthetic output bundle
└── tests/                        # Synthetic multi-CDE fixtures and end-to-end tests
```

---

## Data Schema & Output Format

`convert --out <out>` writes into `<out>/` (`<slug>` is the lower-case project ID):

| Output | Description |
| :--- | :--- |
| `<slug>.cde.json` | Canonical project JSON, schema `cde.project/1` (`cde_json/schemas/cde_project_v1.schema.json`): containers, revisions, statuses, issues, discrepancies and lifecycle events, each with source provenance |
| `00_project_manifest.json` | Runtime vocabulary catalog: sources, profiles, statuses and counts |
| `00_Project_Overview.md` | Human- and AI-readable project overview |
| `<slug>.dna.json` | Compact Digital Building Logbook (DBL) summary |
| `<slug>.chunks.jsonl` | RAG chunks |
| `<slug>.icdd.jsonld` | ISO 21597 ICDD JSON-LD (only with `--profile jsonld-icdd`) |
| `_history/events.jsonl`, `_history/cde_history.db` | Append-only lifecycle ledger and its SQLite index |
| `_library/catalog.jsonl`, `nodes.csv`, `edges.csv` | Plain-file semantic graph |
| `monitoring/` | Delivery controlling (`delivery_controlling.md`), bottleneck KPIs and stakeholder matrix (CSV) |

---

## Quickstart & Usage

```bash
# Install core (Apache-2.0, PyYAML only; optional extras: .[xlsx], .[mcp], .[all])
pip install -e .

# Convert one or more heterogeneous CDE sources (native openCDE, CSV/XLSX, BCF, ICDD, folders)
python3 -m cde_json convert \
  --project-id PRJ01 \
  --project-name "Synthetic Civic Building" \
  --opencde path/to/opencde_snapshot.json \
  --register path/to/thinkproject_export.csv:thinkproject_de \
  --register path/to/dalux_export.xlsx:dalux_en \
  --bcf path/to/issues.bcfzip \
  --icdd path/to/package.icdd \
  --phase-template hoai_lp1_lp9 \
  --profile jsonld-icdd \
  --out _output/PRJ01

# Experimental: match sibling haparchida outputs (tested on synthetic sibling outputs only)
python3 -m cde_json convert --register path/to/export.csv --link-workspace path/to/haparchida_outputs --out _output/PRJ01

# Inspect accumulated lifecycle history
python3 -m cde_json history --history-dir _output/PRJ01/_history

# List the built-in vendor profiles
python3 -m cde_json profiles

# Run optional local read-only stdio MCP server
python3 -m cde_json mcp --output-dir _output/PRJ01

# Run the synthetic end-to-end test suite
python3 -m unittest discover -s tests -v

# Run native openCDE conformance & synthetic scale benchmark
python3 benchmarks/run_benchmarks.py
```

See [`examples/synthetic_civic_project/`](./examples/synthetic_civic_project/) for a complete synthetic output bundle. Its cross-links to other `haparchida-*` outputs come from the synthetic sibling outputs of the tests.

---

## Methodology, Provenance & Privacy

- **Provenance:** normalized values never replace the source: `raw_status` and the original register columns are kept (`unmapped_vendor_fields{}`), and every field records the source it came from.
- **Lifecycle history:** each run appends new events to `_history/events.jsonl` (idempotent by event ID) and rebuilds the SQLite index from it. Containers are matched across CDE migrations like this: a `sha256` already seen under another ID wins, otherwise the mapping YAML (`--id-map`) renames the ID, and otherwise the container ID as written is used.
- **Experimental cross-linking:** `--link-workspace` adds sibling values with `source: "sibling_corrected"` and flags conflicts instead of overwriting. It recognizes only the synthetic sibling outputs of the tests in 0.1.0.
- **Privacy:** the converter runs locally. The optional openCDE client sends read-only `GET` requests and reads its token only from the environment variable `OPENCDE_BEARER_TOKEN` (see [`.env.example`](./.env.example)). `--anonymize --anon-salt <secret>` pseudonymizes person names, e-mail addresses and organizations before you share outputs. All test fixtures and the example bundle are synthetic.

---

## License & Attribution

Licensed under the **[Apache License, Version 2.0](LICENSE)** (`SPDX-License-Identifier: Apache-2.0`).

The licences of the libraries used (PyYAML; optional openpyxl and MCP SDK) and the referenced standards are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [CHANGELOG.md](CHANGELOG.md) for the version history.

---

## Citation, Security & Contributing

- **Citation:** use GitHub's **Cite this repository** button (based on [`CITATION.cff`](CITATION.cff)) or cite DOI [`10.5281/zenodo.24955181`](https://doi.org/10.5281/zenodo.24955181) (all versions; version `0.1.0`: [`10.5281/zenodo.24955182`](https://doi.org/10.5281/zenodo.24955182)).
- **Security & privacy reporting:** see [`SECURITY.md`](SECURITY.md).
- **Issues & contributions:** bug reports and pull requests are welcome through GitHub Issues. Please never attach real project registers; reproduce the problem with synthetic data (see `tests/fixtures/make_synthetic_cde.py`) or use `--anonymize`. Run `python3 -m unittest discover -s tests` before opening a pull request.
