# haparchida-cde-json

Turns the document registers and issue files of a Common Data Environment (CDE) into one AI-readable project JSON with a full lifecycle history, so people and AI can ask which document is current, who approved it, and where delivery is stuck.

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24955181.svg)](https://doi.org/10.5281/zenodo.24955181)

> **Status: version 0.3.0 (early release).** Developed with AI assistance. It has 100 automated tests on synthetic CDE exports (registers, folders, BCF, openCDE and ICDD), phase-gate presets, national role-code packs and the real output formats of its sibling converters, run with Python 3.13 on macOS. Windows and Linux have not been tested yet. Licensed under **Apache-2.0** (see [LICENSE](./LICENSE) and [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).    
> **Standards supported (no conformance claim):** ISO 19650-1/-2/-4 (with 7 role-code packs; `uk_na_2018` uses the role codes of the UK National Annex), DIN SPEC 91391-1/-2, buildingSMART openCDE and BCF, ISO 21597 (ICDD). See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).

---

## Overview

### What it does

- **Reads what a CDE exports:** register lists (CSV, TSV, XLSX, JSON) from thinkproject, Dalux, ACC/BIM 360, Aconex or SharePoint through built-in profiles, ISO 19650 folders, BCF issue archives, buildingSMART openCDE snapshots and ISO 21597 ICDD containers.
- **Writes one canonical project file** (`cde.project/1`): every container with its revisions, ISO 19650 status and suitability, issues and discrepancies, each value with its source. Unknown register columns are kept, never dropped.
- **Keeps the lifecycle history:** an append-only event log across runs, also when a project moves from one CDE to another.
- **Reports delivery:** phase gates with full completeness checks (`iso19650_gates` default, plus `hoai_lp1_lp9`, `riba_2020`, `sia_112`, `lm_vm_2023`, `eu_dbl_lifecycle` and `dbl_handover`; archived containers excluded from active `Published` gates), approval bottlenecks, rejection churn and who provides or uses which data.
- **Feeds AI tools:** an overview in Markdown, RAG chunks, a plain-file graph and an optional read-only MCP server.
- **Pseudonymizes** people's names, e-mail addresses and organizations on request, before you share the output.

### When to use it

| You have or want | Use |
|---|---|
| A register export from a CDE, or a project folder named by ISO 19650 | `cde-json convert --register …` or `--folder …` |
| BCF issues, an openCDE snapshot or an ICDD container | `cde-json convert --bcf …`, `--opencde …` or `--icdd …` |
| To know which revision is current, who approved it and when | `cde-json history`, or the MCP tool `get_container_lineage` |
| Phase-gate reports and approval bottlenecks | `cde-json convert --phase-template …`, then the files in `monitoring/` |
| To check the register against the drawings' title blocks and the IFC model | `sync` in `haparchida-aec-orchestrator` (cde-json's own `--link-workspace` is experimental) |
| The content of drawings or models themselves | `haparchida-vectorpdf-json` or `haparchida-ifc-json` |

### Commands, MCP tools and skills

<!-- usage-table:start -->
| To do this | Command | MCP tool | Agent kit |
|---|---|---|---|
| Convert a CDE register (CSV, TSV, XLSX, JSON) | `cde-json convert --register <file>:<profile> --out <dir>` | — | `cde-register-conversion` (skill)<br>`cde-lifecycle-specialist` (agent) |
| See which register profiles are built in | `cde-json profiles` | — | `cde-register-conversion` (skill) |
| Convert an ISO 19650 folder, BCF issues, an openCDE snapshot or an ICDD container | `cde-json convert --folder <dir> --out <dir>`<br>`cde-json convert --bcf <file> --out <dir>`<br>`cde-json convert --opencde <file> --out <dir>`<br>`cde-json convert --icdd <file> --out <dir>` | — | `cde-register-conversion` (skill) |
| Share the output without people's names | `cde-json convert --register <file> --anonymize --anon-salt <salt> --out <dir>` | — | `cde-register-conversion` (skill) |
| Follow one container through its revisions and approvals | `cde-json history --history-dir <dir> --container-id <id>` | `get_container_lineage` | `cde-lifecycle-specialist` (agent) |
| Ask an assistant about containers, statuses and delivery KPIs | `cde-json mcp --output-dir <dir>` | `get_project_manifest`<br>`query_containers`<br>`get_lifecycle_kpis` | `cde-lifecycle-specialist` (agent) |
| Evaluate ISO 19650-4 5C MIDP/TIDP delivery readiness and read registry context back | `cde-json convert --register <file> --midp <file> --out <dir>`<br>`cde-json convert --register <file> --context <registry> --out <dir>` | — | `information-manager-ilc` (agent) |
| Check the register against drawings and models | `haparchida-aec-orchestrator sync <project>` | `get_entity` (hub)<br>`trace_artifact` (hub) | `orchestrator-reconcile` (skill) |
| Link sibling outputs inside cde-json (experimental) | `cde-json convert --register <file> --link-workspace <project> --out <dir>` | `trace_artifact_context` | — |

Rows that name `haparchida-aec-orchestrator`, a tool marked "(hub)" or the agent kit use the orchestrator, [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator). The agent kit (skills, agents, workflows) lives there and works with any AI assistant.
<!-- usage-table:end -->

Input formats, reconciliation across CDE migrations and lifecycle monitoring in detail: [docs/reference.md](docs/reference.md). A one-page picture ([SVG](docs/overview.svg), [PNG](docs/overview.png)) and flowcharts of the steps are in [docs/how-it-works.md](docs/how-it-works.md). Supported standards, and what was tested: [docs/standards-and-testing.md](docs/standards-and-testing.md).

### The haparchida series

<!-- series-map:start -->
`haparchida-cde-json` is part of the six-repository `haparchida` AEC series (with `haparchida-dms_ecm-json` noted as an optional future external repository). They share no code: each one reads its own inputs and writes plain files (including `haparchida.card/1` cards) that the others can read. Solid lines are implemented; dashed lines mark optional future external extensions.

```mermaid
flowchart LR
    PDFMD["haparchida-pdf-markdown<br/>reports and standards"]
    VPDF["haparchida-vectorpdf-json<br/>vector drawings"]
    IFC["haparchida-ifc-json<br/>IFC models"]
    OUTLOOK["haparchida-outlook-markdown<br/>e-mails (Outlook macro)"]
    CDE["haparchida-cde-json<br/>CDE registers"]
    DMS["haparchida-dms_ecm-json<br/>optional future external repo"]
    CARDS["native cards<br/>haparchida.card/1"]
    ADAPTER["hub adapters<br/>PDF / mail / IDS / SHACL"]
    HUB["haparchida-aec-orchestrator<br/>registry, export, bench, local AI"]
    CTX("--context feedback<br/>cde, ifc, vectorpdf")
    PDFMD -- "vector-drawing pages" --> VPDF
    CDE & IFC & VPDF --> CARDS
    PDFMD & OUTLOOK --> ADAPTER
    CARDS --> HUB
    ADAPTER --> HUB
    DMS -.-> HUB
    HUB --> CTX
    classDef me fill:#dbe4ff,stroke:#3b5bdb,stroke-width:3px
    classDef dev fill:#f8f9fa,stroke:#868e96,stroke-dasharray:5 5
    classDef step fill:#ffffff,stroke:#adb5bd
    class DMS dev
    class CARDS,ADAPTER,CTX step
    class CDE me
```

How `haparchida-cde-json` relates to the others:

| With | What flows | State |
|---|---|---|
| [`haparchida-ifc-json`](https://github.com/sw-83/haparchida-ifc-json) | cde-json's `--link-workspace` links the model's `00_manifest.json` to its register container (by SHA-256, then file name) and fills the document type | experimental (superseded by hub sync) |
| [`haparchida-vectorpdf-json`](https://github.com/sw-83/haparchida-vectorpdf-json) | cde-json's `--link-workspace` links each drawing JSON to its container (by SHA-256, plan ID or file name) and compares the title-block status with the matching register revision | experimental (superseded by hub sync) |
| [`haparchida-pdf-markdown`](https://github.com/sw-83/haparchida-pdf-markdown) | cde-json's `--link-workspace` links pdf-markdown catalog rows (`_library/catalog.jsonl`) to containers by SHA-256 or file name | experimental (superseded by hub sync) |
| [`haparchida-outlook-markdown`](https://github.com/sw-83/haparchida-outlook-markdown) | cde-json's `--link-workspace` links e-mail notes to containers by attachment file name or a container ID in the subject | experimental (superseded by hub sync) |
| [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) | cde-json writes its own `haparchida.card/1` bundle card (containers, revisions, BCF issues), evaluates ISO 19650-4 5C MIDP (`--midp`), and reads `_orchestrator/registry.json` back with `--context` | implemented |
<!-- series-map:end -->

#### Series Architecture & 6-Repository Static Analysis Snapshot

[![haparchida AEC Series — Architecture and 6-Repository Static Analysis Snapshot](https://raw.githubusercontent.com/sw-83/haparchida-aec-orchestrator/main/docs_repository_visualisation/series_analysis_snapshot.png)](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs_repository_visualisation)

| Scope | Direct links |
|---|---|
| **All 6 repositories** | [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) · [`haparchida-cde-json`](https://github.com/sw-83/haparchida-cde-json) · [`haparchida-ifc-json`](https://github.com/sw-83/haparchida-ifc-json) · [`haparchida-vectorpdf-json`](https://github.com/sw-83/haparchida-vectorpdf-json) · [`haparchida-pdf-markdown`](https://github.com/sw-83/haparchida-pdf-markdown) · [`haparchida-outlook-markdown`](https://github.com/sw-83/haparchida-outlook-markdown) |
| **Hub main folders** | [`aec_orchestrator/contract/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/contract) · [`aec_orchestrator/sync/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/sync) · [`aec_orchestrator/adapters/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/adapters) · [`aec_orchestrator/agent_kit/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/aec_orchestrator/agent_kit) · [`docs/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs) · [`docs_repository_visualisation/`](https://github.com/sw-83/haparchida-aec-orchestrator/tree/main/docs_repository_visualisation) |

For the full interactive offline page (2D Dependency Star Map, 3D Data-Flow Layers L0–L6, and filterable repository diagnosis), download [`haparchida-aec-orchestrator`](https://github.com/sw-83/haparchida-aec-orchestrator) and open `docs_repository_visualisation/index.html` in a browser.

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
│   ├── run_benchmarks.py         # synthetic scale benchmark with openCDE input
│   └── BENCHMARK_REPORT.md
├── docs/
│   ├── how-it-works.md           # Flowcharts: steps in order, reconciliation, history ledger
│   ├── standards-and-testing.md  # Supported standards, tested and not tested
│   ├── test-results.md           # A recorded test run on open building data
│   ├── reference.md              # Details: input formats, reconciliation, lifecycle monitoring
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
│   ├── midp.py                   # Delivery check against an MIDP/TIDP plan (`--midp`)
│   ├── card_writer.py            # `haparchida.card/1` card for the orchestrator
│   ├── context.py                # Reads the orchestrator's registry (`--context`)
│   ├── contract/                 # Pinned copy of the card contract kit (do not edit)
│   ├── contract_pin.py           # Expected hash of that copy
│   ├── graph.py                  # Plain-file graph (`_library/`) and stakeholder matrix
│   ├── render.py                 # Manifest, project JSON, DNA, overview and chunk writers
│   ├── anonymize.py              # Deterministic salted pseudonymizer (`--anonymize`)
│   ├── mcp_server.py             # Optional local read-only stdio MCP server
│   ├── adapters/                 # Tabular registers, ISO 19650 folders, BCF-XML, openCDE, ICDD
│   ├── exporters/                # Optional JSON-LD / ISO 21597 ICDD export
│   ├── profiles/                 # YAML vendor profiles
│   ├── templates/                # YAML phase-gate templates (`iso19650_gates`, `hoai_lp1_lp9`, `riba_2020`, `sia_112`, `lm_vm_2023`, `eu_dbl_lifecycle`, `dbl_handover`)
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
| `00_Project_Overview.md` | Human- and AI-readable project overview, with BCF issues listed per source |
| `<slug>.dna.json` | Compact Digital Building Logbook (DBL) summary |
| `<slug>.chunks.jsonl` | RAG chunks: project manifest, one per discipline, container lineage, and one per BCF issue record (named after its source) |
| `<slug>.card.json` | Card for `haparchida-aec-orchestrator`, schema `haparchida.card/1`: containers, revisions and BCF issues with their evidence |
| `<slug>.icdd.jsonld` | ISO 21597 ICDD JSON-LD (only with `--profile jsonld-icdd`) |
| `_history/events.jsonl`, `_history/cde_history.db` | Append-only lifecycle ledger and its SQLite index |
| `_library/catalog.jsonl`, `nodes.csv`, `edges.csv` | Plain-file semantic graph |
| `monitoring/` | Delivery controlling (`delivery_controlling.md`), bottleneck KPIs and stakeholder matrix (CSV); with `--midp` also `midp_5c_report.json` and `.md` |

---

## Quickstart & Usage

**Install** (Python 3.10+; core dependency PyYAML; optional extras `.[xlsx]`, `.[mcp]`, `.[all]`; the tests need `.[xlsx]`):

```bash
pip install -e .
```

**Convert** one or more CDE sources into one project (`python3 -m cde_json` works the same as `cde-json`):

```bash
cde-json convert \
  --project-id PRJ01 \
  --project-name "Synthetic Civic Building" \
  --opencde path/to/opencde_snapshot.json \
  --register path/to/thinkproject_export.csv:thinkproject_de \
  --register path/to/dalux_export.xlsx:dalux_en \
  --bcf path/to/issues.bcfzip \
  --icdd path/to/package.icdd \
  --phase-template iso19650_gates \
  --profile jsonld-icdd \
  --out _output/PRJ01
```

Built-in `--phase-template` presets: `iso19650_gates` (default), `hoai_lp1_lp9` (DE), `riba_2020` (UK), `sia_112` (CH), `lm_vm_2023` (AT), `eu_dbl_lifecycle` (EU), `dbl_handover`, or any custom YAML path.

**Check a delivery plan, use the registry of `haparchida-aec-orchestrator`, or share without names:**

```bash
cde-json convert --register path/to/export.csv --midp path/to/midp.yaml --out _output/PRJ01
cde-json convert --register path/to/export.csv --context path/to/project/_orchestrator/registry.json --out _output/PRJ01
cde-json convert --register path/to/export.csv --anonymize --anon-salt "$MY_SECRET_SALT" --out _output/shared
```

`--generated-at <time>` or the environment variable `SOURCE_DATE_EPOCH` fixes the timestamp, so two runs on the same files give the same output.

**Look up profiles and history, or ask through MCP:**

```bash
cde-json profiles                                      # built-in register profiles
cde-json history --history-dir _output/PRJ01/_history  # accumulated lifecycle history
cde-json mcp --output-dir _output/PRJ01                # local read-only MCP server (needs .[mcp])
```

**Experimental:** link the outputs of the other haparchida converters in a project folder:

```bash
cde-json convert --register path/to/export.csv --link-workspace path/to/haparchida_outputs --out _output/PRJ01
```

**Tests and benchmark:**

```bash
python3 -m unittest discover -s tests -v
python3 benchmarks/run_benchmarks.py                   # synthetic scale benchmark with openCDE input
```

See [`examples/synthetic_civic_project/`](./examples/synthetic_civic_project/) for a complete synthetic output bundle, made with `--phase-template hoai_lp1_lp9`. Its cross-links come from small synthetic files in the real output formats of the sibling converters (`tests/fixtures/make_synthetic_cde.py`).

---

## Methodology, Provenance & Privacy

- **Provenance:** normalized values never replace the source: `raw_status` and the original register columns are kept (`unmapped_vendor_fields{}`), and every field records the source it came from.
- **Lifecycle history:** each run appends new events to `_history/events.jsonl` (idempotent by event ID), adds an event when a revision has another status than in the last run, and rebuilds the SQLite index. Containers are matched across CDE migrations like this: a `sha256` already seen under another ID wins (later revisions of the renamed ID follow), otherwise the mapping YAML (`--id-map`) renames the ID, and otherwise the container ID as written is used.
- **Experimental cross-linking:** `--link-workspace` adds sibling values with `source: "sibling_corrected"` and flags conflicts instead of overwriting. A drawing's title-block status is compared with the register revision the drawing belongs to (matched by hash, file name or revision label), never with the container's latest status.
- **Privacy:** the converter runs locally. The optional openCDE client sends read-only `GET` requests and reads its token only from the environment variable `OPENCDE_BEARER_TOKEN` (see [`.env.example`](./.env.example)). `--anonymize --anon-salt <secret>` pseudonymizes person names, e-mail addresses and organizations before you share outputs. The salt is required and should stay secret: anyone who knows it can test names against the pseudonyms. Known names are also replaced in titles, file names, remarks and review outcomes; container, revision and issue IDs stay as they are. A name that appears only in free text cannot be recognized, so read the output before you share it. All test fixtures and the example bundle are synthetic.
- **Test results:** a recorded run on the open Duplex Apartment and Schependomlaan data, with all inputs, `--link-workspace` and the MCP tools, is in [docs/test-results.md](./docs/test-results.md).

---

## License & Attribution

Licensed under the **[Apache License, Version 2.0](LICENSE)** (`SPDX-License-Identifier: Apache-2.0`).

The licences of the libraries used (PyYAML; optional openpyxl and MCP SDK) and the referenced standards are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). See [CHANGELOG.md](CHANGELOG.md) for the version history.

---

## Citation, Security & Contributing

- **Citation:** use GitHub's **Cite this repository** button (based on [`CITATION.cff`](CITATION.cff)) or cite DOI [`10.5281/zenodo.24955181`](https://doi.org/10.5281/zenodo.24955181) (all versions; it resolves to the latest).
- **Security & privacy reporting:** see [`SECURITY.md`](SECURITY.md).
- **Issues & contributions:** bug reports and pull requests are welcome through GitHub Issues. Please never attach real project registers; reproduce the problem with synthetic data (see `tests/fixtures/make_synthetic_cde.py`) or use `--anonymize --anon-salt <secret>`. Run `python3 -m unittest discover -s tests` before opening a pull request.
