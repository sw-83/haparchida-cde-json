# Supported Standards and Test Coverage

This document describes how **`haparchida-cde-json`** relates to European, international, and national AEC digitalisation standards, what has been verified through automated tests and open building datasets, and what has **not** yet been tested.

"Supported" means that the tool reads, writes or checks data of this kind. It is not a claim of conformance, certification or legal compliance.

## 1. European & International Standards Supported

| Standard / Regulation | Scope in `haparchida-cde-json` | Status |
| :--- | :--- | :--- |
| **ISO 19650-1 / -2** (CDE Information Containers & States) | Parses 7-field container IDs, normalizes statuses (`WIP`, `Shared`, `Published`, `Archived`) and suitability codes (`S0`–`S7`, `A1`–`A9`, `B1`–`B9`, `CR`) while keeping `raw_status` and `unmapped_vendor_fields`. | Supported |
| **ISO 19650-4** (Information Exchange & 5C Acceptance) | Evaluates MIDP/TIDP schedules (`--midp`) across all 5C criteria (**Conformity**, **Continuity**, **Consistency**, **Completeness**, **Communication**) into `monitoring/midp_5c_report.{json,md}`. | Supported |
| **buildingSMART openCDE Documents API** | Read-only (`GET`) snapshot ingestion (`--opencde`) and optional token-authenticated client (`OPENCDE_BEARER_TOKEN`). | Supported |
| **buildingSMART BCF-XML (2.0 / 2.1 / 3.0)** | Ingests `.bcf` / `.bcfzip` archives (`--bcf`), preserves per-source issue records, links `DocumentReference` / `Selection` / `Components`, and emits PII-free `issue` subjects in `<slug>.card.json`. | Supported |
| **ISO 21597-1 / -2** (ICDD) | Ingests `.icdd` containers (`--icdd`) with archive-relative hashes and directed `LinkElement` relations; optional JSON-LD export (`--profile jsonld-icdd`). | Supported |
| **EU Digital Building Logbook (DBL / EPBD 2024)** | Emits `<slug>.dna.json` (`cde.project_dna/1`) handover summary and ships country-neutral `eu_dbl_lifecycle` phase-gate template. | Supported |
| **EU GDPR (Reg. (EU) 2016/679)** | Deterministic 2-pass word-boundary pseudonymization (`--anonymize --anon-salt`) plus provenance without personal data (`provenance.originator_org`, `provenance.contractual_role`, `provenance.actor_hash`) in native `haparchida.card/1` cards. | Design aim, no conformance claim |

## 2. National Role-Code Packs and Phase Templates

| Jurisdiction | National Standard / Regulation | What `haparchida-cde-json` provides |
| :--- | :--- | :--- |
| **Pan-European (Default)** | **ISO 19650-2 Generic Gates** | Default `--phase-template iso19650_gates` (`Brief`, `Design`, `Construction`, `Handover`) + `eu_dbl_lifecycle`. |
| **Germany (DE)** | **DIN SPEC 91391**, **HOAI LP 1–9** | `de_din_spec_91391` role table, `hoai_lp1_lp9` template, DE status/phase normalization (`LPH 5`/`LP 5` → `LP5`, `Freigegeben`, `Geprüft`), vendor profiles (`thinkproject_de`, `dalux_en`, `aconex`, `acc_bim360`). |
| **United Kingdom (UK)** | **ISO 19650-2 UK NA (2018)**, **RIBA Plan of Work 2020** | `uk_na_2018` role table, `riba_2020` template (`Stage 0`–`Stage 7`). |
| **Switzerland (CH)** | **SIA 112**, **SIA 2051** | `sia_112` template (`Phase 11`–`53`), `ch_sia_2051` role table. |
| **Austria (AT)** | **LM.VM 2023**, **ÖNORM A 6241** | `lm_vm_2023` template, `at_oenorm_a6241` role table. |
| **France (FR)** | **XP P07-150** | `fr_xp_p07_150` role table. |
| **Netherlands (NL)** | **NL-ILS / Basis ILS** | `nl_ils` role table. |

## 3. What Has Been Tested (Verified)

| Area | Verification Method | Result |
| :--- | :--- | :--- |
| **Multi-CDE Reconciliation & History Ledger** | Automated unit/integration tests across CSV/TSV/XLSX/JSON registers, ISO 19650 folders, BCF 2.1, openCDE JSON, and `.icdd` archives. | Covered by the automated tests |
| **MIDP / TIDP 5C Delivery Controlling** | YAML & CSV schedule evaluation across all 5C checks (conformity, continuity, consistency, completeness, communication). | Verified |
| **Phase Templates & Role-Code Packs** | Unit tests covering `iso19650_gates`, `hoai_lp1_lp9`, `riba_2020`, `sia_112`, `lm_vm_2023`, `eu_dbl_lifecycle`, and all 7 role-code packs. | Verified |
| **Native Card Writer & `--context` Loop** | Native `<slug>.card.json` validated against `haparchida.card/1` (kit `c78d70ba213d`); `--context` non-destructive gap-fill & 0-echo check. | Verified |
| **Open Building Datasets (Duplex Apartment, Schependomlaan BCF)** | Real BCF-XML ingestion (Schependomlaan) and derived Duplex CDE register + multi-tool reconciliation. | Verified |
| **Anonymization & PII Scrubbing** | Two-pass contact/email/title scrubbing and a check that cards contain no e-mail addresses or local paths. | Verified |

## 4. What Has NOT Been Tested / Known Limitations

| Area | Status | Notes / Risk |
| :--- | :--- | :--- |
| **Live SaaS openCDE API Servers** | Not tested against live vendor servers | Tested on static JSON snapshots only; live OAuth2 / pagination / vendor-specific openCDE extensions (Autodesk ACC, Trimble Connect, Dalux, Thinkproject) are untested. |
| **Real Commercial CDE Exports (ACC, Aconex, Thinkproject, Dalux)** | Synthetic & derived registers only | Built-in YAML vendor profiles map documented column names, but real tenant-customized exports may require custom YAML profiles. |
| **BCF 3.0 Complex Viewpoints / Snapshots** | Metadata & references only | Parses topics, statuses, priorities, comments, `DocumentReference`, and component GUIDs; 3D camera viewpoints and PNG snapshots are not rendered. |
| **`--link-workspace` Direct Federation** | Experimental | Direct sibling linking works on synthetic/Duplex outputs, but multi-tool reconciliation is superseded by `haparchida-aec-orchestrator sync`. |
| **Windows & Linux Runtime Execution** | Developed & tested on macOS | Written portably with Windows path handling (`parse_register_arg`), but full test runs have only executed on macOS. |
