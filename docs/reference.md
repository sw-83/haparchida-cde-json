# haparchida-cde-json: reference

Details that the [README](../README.md) leaves out. Flowcharts of the steps are in [how-it-works.md](how-it-works.md). A recorded test run on an open building dataset is in [test-results.md](test-results.md).

## Key features in detail

1. **Multi-Format CDE Ingestion + Native `openCDE` Benchmark Target:**
   - **Native `buildingSMART openCDE`** Documents API & BCF API snapshot adapter (primary conformance benchmark).
   - **Declarative YAML Vendor Profiles** (`thinkproject_de`, `dalux_en`, `acc_bim360`, `aconex`, `sharepoint_register`, `iso19650_generic`) for CSV/TSV/XLSX/JSON *Planlisten* with **zero-drop column conservation** (`unmapped_vendor_fields{}`). Dates such as `02/03/2026` are read in the order that a day above 12 in the same column shows; otherwise the field stays empty with a warning. Your own profile can set `date_order: day_first` or `date_order: month_first`.
   - **ISO 19650 Folder Scanner**, **BCF-XML (`.bcf`/`.bcfzip`)**, and **ISO 21597 ICDD (`.icdd`)** readers.
2. **ISO 19650 Core + Multi-CDE Handover Reconciliation:**
   - Normalizes localized DE/EN statuses and ISO 19650 suitability codes (`S0`–`S7`, `A1`–`A9`, `B1`–`B9`, `CR`) into canonical states (`WIP`, `Shared`, `Published`, `Archived`) while preserving `raw_status` and full source provenance; uses dedicated folder-level status rules (`from_folder=True`) so project folders like `A1_Building` or `S1_South` are not misclassified, and supports 7 role-code packs (`generic`, `uk_na_2018`, `de_din_spec_91391`, `at_oenorm_a6241`, `ch_sia_2051`, `fr_xp_p07_150`, `nl_ils`).
   - Orders revisions semantically and naturally (`P01 < P02 < P10 < C01 < C02`), reads BCF `<Selection>` (ignoring hidden `<Visibility><Exceptions>`), keys ICDD payload hashes by full archive-relative path while preserving directed `hasFromLinkElement → hasToLinkElement` links, and runs 2-pass word-boundary anonymization (`--anonymize`, covering contacts, comments, unmapped fields and BCF titles).
   - Maintains an immutable append-only `_history/events.jsonl` ledger + reproducible SQLite index (`_history/cde_history.db`) and reconciles containers across CDE migrations (a `sha256` already seen under another ID wins, also for the later revisions of that ID, then the mapping YAML, then the container ID as written).
3. **Cross-`haparchida` Metadata Matching, Verification & Correction (`--link-workspace`, experimental):**
   - Links sibling outputs to containers, fills missing fields with provenance (today the document type from IFC manifests) and flags conflicts (e.g., register says `Published` while the drawing title block says `Vorabzug`) without silent overwrites. Checked against the real output formats of the sibling converters (see above).
4. **Lifecycle Monitoring, Delivery Controlling & DBL Handover:**
   - Pluggable YAML phase-gate templates with neutral `iso19650_gates` as default plus European presets (`hoai_lp1_lp9`, `riba_2020`, `sia_112`, `lm_vm_2023`, `eu_dbl_lifecycle`, `dbl_handover`), full completeness gating (`PASS` vs. `WARN_PARTIAL`, excluding `Archived` containers from active `Published` gates, also when an older record of the same phase was `Published`), phase-label normalization (`LPH 5`/`LP 5`, `RIBA Stage 4`, `SIA 32`), approval bottleneck & rejection-churn KPIs, Stakeholder `data_provider` / `data_user` matrix, compact DBL **`<slug>.dna.json`**, RAG `.chunks.jsonl`, optional **`--profile jsonld-icdd`**, and optional local read-only **MCP server**.

5. **Cards and registry context for `haparchida-aec-orchestrator`:**
   - Every conversion also writes `<slug>.card.json` (`haparchida.card/1`): containers, revisions and BCF issues with their evidence. People appear only as roles; a name hash is added only with your own `--anon-salt`.
   - `--context <registry.json>` adds `context_fills` and `cross_checks` from the orchestrator's registry. Observed values are never changed.
   - `--midp <plan.yaml|plan.csv>` checks the containers against a delivery plan (conformity, continuity, consistency, completeness, communication). `required_status` is `WIP`, `Shared` or `Published`; an unknown word stops the run. The check writes `monitoring/midp_5c_report.json` and `.md`.
   - `--generated-at <time>`, or the environment variable `SOURCE_DATE_EPOCH`, fixes the timestamp.

## The full introduction

An **Apache-2.0**, local-first, zero-database Python converter that transforms heterogeneous **Common Data Environment (CDE)** metadata exports, ISO 19650 folder registers, **BCF-XML** issue archives, **ISO 21597 ICDD** containers, and **buildingSMART openCDE** snapshots into a unified, AI-readable **Canonical Project JSON (`cde.project/1`)**, append-only lifecycle history, semantic graph, and project-management monitoring dashboard.
