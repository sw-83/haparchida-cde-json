# How haparchida-cde-json works

This page explains what happens between a CDE export and the files that `cde-json convert` writes. The picture is the quick overview; the sections after it show the order of the steps, how containers are reconciled across CDE systems, and what the history ledger keeps.

![Overview of haparchida-cde-json: CDE data is read by one adapter per source type, containers are reconciled across CDE systems, optionally matched with sibling outputs (experimental) and pseudonymized; the pipeline then records the history, builds a graph and monitoring reports and writes the project files.](overview.svg)

Vector version: [overview.svg](overview.svg). Raster version: [overview.png](overview.png) (2400 × 1554 pixels).

> **Reading the picture:** solid blue steps always run, dashed steps need a flag, the orange step is experimental, and dotted boxes are planned. Everything except the planned parts exists in version 0.1.0.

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
3. **Match sibling outputs (experimental, `--link-workspace`).** Adds missing values from other `haparchida-*` outputs with `source: "sibling_corrected"` and flags conflicts instead of overwriting. In version 0.1.0 it recognizes only the synthetic sibling outputs of the tests.
4. **Pseudonymize (`--anonymize`).** Runs before anything is written. Person names, e-mail addresses and organizations are replaced in revisions, BCF issues, lifecycle events, stakeholders and discrepancies, the same way on every run. File names and container titles are not changed, so check them before you share the output. The default salt is public; pass your own with `--anon-salt`.
5. **Record the history.** New lifecycle events are appended to `_history/events.jsonl` once (by event ID), and the SQLite index `cde_history.db` is rebuilt from that file. See section 3.
6. **Graph and controlling.** Writes the plain-file graph (`_library/`) and the monitoring reports (`monitoring/`): stakeholder matrix, bottleneck and revision-churn KPIs, and phase-gate checks from a template (`hoai_lp1_lp9` by default, or `iso19650_gates`, `dbl_handover`).
7. **Write the project files.** The canonical JSON (`cde.project/1`), the manifest, the Markdown overview, the summary and the RAG chunks. With `--profile jsonld-icdd` a JSON-LD file for ISO 21597 is added.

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
| Graph tools | `_library/nodes.csv` and `_library/edges.csv` |

The full list of outputs is in the [README](../README.md#data-schema--output-format).

---

## 5. How it fits the haparchida series

`haparchida-cde-json` is a standalone repository and does not import code from its siblings. Today it works on its own. Two things are planned, both through the `haparchida-aec-orchestrator` hub, which is not released yet: a card file per run that lists what the register says about each container, and a `--context` option that reads a project registry back. Until then, `--link-workspace` stays experimental.
