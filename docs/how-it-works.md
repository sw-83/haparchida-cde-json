# How haparchida-cde-json works

This page explains what happens between a CDE export and the files that `cde-json convert` writes. The picture is the quick overview; the sections after it show the order of the steps, how containers are reconciled across CDE systems, and what the history ledger keeps.

![Overview of haparchida-cde-json: CDE data is read by one adapter per source type, containers are reconciled across CDE systems, optionally matched with sibling outputs (experimental) and pseudonymized; the pipeline then records the history, builds a graph and monitoring reports and writes the project files.](overview.svg)

Vector version: [overview.svg](overview.svg). Raster version: [overview.png](overview.png) (2400 × 1710 pixels).

> **Reading the picture:** solid blue steps always run, dashed steps need a flag, and the orange step is experimental. Everything shown exists in version 0.3.0.

---

## 1. The steps in order

```mermaid
flowchart TD
    A["CDE data<br/>register, folder, openCDE, BCF, ICDD"] --> B["1 Read the sources<br/>one adapter per type<br/>raw values and unmapped columns kept"]
    B --> C["2 Reconcile across CDEs<br/>(section 2)"]
    C --> D{"--link-workspace?"}
    D -- yes --> E["3 Match sibling outputs<br/>experimental"]
    D -- no --> F{"--anonymize?"}
    E --> F
    F -- yes --> G["4 Pseudonymize"]
    F -- no --> H["5 Record the history<br/>_history/"]
    G --> H
    H --> I["6 Graph and controlling<br/>_library/, monitoring/"]
    I --> J["7 Write the project files"]
```

1. **Read the sources.** There is one adapter per source type. A register (CSV, TSV, XLSX or JSON) is mapped by a YAML vendor profile (`thinkproject_de`, `dalux_en`, `acc_bim360`, `aconex`, `sharepoint_register` or `iso19650_generic`). Columns that a profile does not map are kept in `unmapped_vendor_fields`. German and English statuses become the ISO 19650 states `WIP`, `Shared`, `Published` and `Archived`; the original text stays in `raw_status`.
2. **Reconcile across CDEs.** The same file can appear in several systems under different IDs. See section 2.
3. **Match sibling outputs (experimental, `--link-workspace`).** Adds missing values from other `haparchida-*` outputs with `source: "sibling_corrected"` and flags conflicts instead of overwriting. It reads the real outputs of `haparchida-ifc-json` (`00_manifest.json`), `haparchida-vectorpdf-json` (drawing JSON), `haparchida-pdf-markdown` (`_library/catalog.jsonl`) and `haparchida-outlook-markdown` (e-mail notes). A title-block status is compared with the register revision the drawing belongs to, so an older revision is not flagged.
4. **Pseudonymize (`--anonymize`).** Runs in two passes before anything is written: Pass 1 collects every actor, contact and organization across stakeholders, revisions, BCF issues and events; Pass 2 scrubs free-text comments, BCF titles/descriptions, unmapped fields and discrepancies using word-boundary matching so short names do not corrupt longer words. File names and container titles are not changed, so check them before you share the output. It needs your own secret salt (`--anon-salt`); without one, cde-json stops before it writes anything.
5. **Record the history.** New lifecycle events are appended to `_history/events.jsonl` once (by event ID), also when the same revision has another status than in the last run, and the SQLite index `cde_history.db` is rebuilt from that file. See section 3.
6. **Graph and controlling.** Writes the plain-file graph (`_library/`) and the monitoring reports (`monitoring/`): stakeholder matrix, bottleneck and revision-churn KPIs, and phase-gate checks with full completeness gating (`PASS` vs. `WARN_PARTIAL`, excluding `Archived` from active `Published` gates) from a template (`iso19650_gates` by default, or `hoai_lp1_lp9`, `riba_2020`, `sia_112`, `lm_vm_2023`, `eu_dbl_lifecycle`, `dbl_handover`).
7. **Write the project files.** The canonical JSON (`cde.project/1`), the manifest, the Markdown overview, the summary, the RAG chunks and the card `<slug>.card.json` for `haparchida-aec-orchestrator`. With `--profile jsonld-icdd` a JSON-LD file for ISO 21597 is added.

---

## 2. Reconciling containers across CDE handovers

When a project moves between CDE systems, the same document often gets a new ID. The reconciliation keeps one container per document and records where the old ID came from.

```mermaid
flowchart TD
    R["A revision<br/>container ID, SHA-256, upload date"] --> M{"ID listed in the<br/>mapping file (--id-map)?"}
    M -- yes --> M1["use the mapped ID"]
    M -- no --> M2["keep the ID as written"]
    M1 --> S{"Same SHA-256 already seen<br/>under another ID?"}
    M2 --> S
    S -- yes --> S1["use that container's ID<br/>(the hash wins)"]
    S -- no --> C{"ID differs from<br/>the one as written?"}
    S1 --> C
    C -- yes --> L["record it: MIGRATED_FROM link<br/>and cde_migrated event"]
    C -- no --> A["add the revision to the container<br/>(created on first sight)"]
    L --> A
    A --> X{"Same revision ID, different<br/>hash in two sources?"}
    X -- yes --> W["flag sha256_mismatch_same_revision"]
    X -- no --> Z["done"]
```

- **Order of the revisions:** dated revisions are processed in upload order; undated observations come before dated ones.
- **Nothing is overwritten:** each revision keeps its own status, hash and source. A hash conflict becomes a discrepancy flag, never a silent choice.
- **Container ID as written** means the ID in the source, trimmed. If a register has no ID, it is derived from the file name without its revision suffix.

---

## 3. What the history ledger keeps

`_history/events.jsonl` is append-only. Each event has an ID built from the project, container, revision, event type and source, so running the same conversion again adds nothing. The event types are:

| Event | When |
|---|---|
| `container_created`, `revision_uploaded` | first and later revisions of a container |
| `cde_migrated` | a container was reconciled from another ID |
| `status_changed` | a revision's status differs from the previous revision's |
| `approved` | the review outcome says approved (or "freigegeben"), or the status is `Published` |
| `rejected` | the review outcome says rejected (or "abgelehnt") or asks for a revision |
| `bcf_opened`, `bcf_resolved` | a BCF issue was read; its status is closed, resolved or done |
| `metadata_corrected` | a value was added from a sibling output (experimental) |

Read the ledger with `cde-json history --history-dir <out>/_history`.

---

## 4. Which file to open first

| You want | Open |
|---|---|
| A briefing for people and AI | `00_Project_Overview.md` |
| The complete structured record | `<slug>.cde.json` (`cde.project/1`) |
| What is late or blocked | `monitoring/delivery_controlling.md` and `monitoring/bottlenecks_and_kpis.csv` |
| Graph tools | `_library/nodes.csv` and `_library/edges.csv` (one `BcfIssue` node per source record, joined by `SAME_TOPIC`) |

The full list of outputs is in the [README](../README.md#data-schema--output-format).

---

## 5. How it fits the haparchida series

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
