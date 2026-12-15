---
schema: "cde.project/1"
project_id: "PRJ01"
project_name: "Synthetic Civic Building"
lifecycle_framework: "ISO_19650+HOAI"
cde_sources: ["cde_fixture_a_thinkproject_de", "cde_fixture_b_dalux_site", "cde_folder_iso19650_folder", "cde_opencde_fixture_d_opencde_snapshot", "bcf_fixture_c_issues", "icdd_fixture_d_permit_package"]
container_count: 6
revision_count: 10
published_pct: 83.3
open_bcf_issues: 2
discrepancy_count: 1
sibling_correction_count: 1
anonymized: false
---

# Project Spine: `PRJ01` — Synthetic Civic Building

## AI Quick-Read Briefing
- **CDE Sources Ingested (6):** `cde_fixture_a_thinkproject_de` (thinkproject_de), `cde_fixture_b_dalux_site` (dalux_en), `cde_folder_iso19650_folder` (iso19650_folder_tree), `cde_opencde_fixture_d_opencde_snapshot` (buildingSMART_openCDE_v1), `bcf_fixture_c_issues` (buildingSMART_BCF_XML), `icdd_fixture_d_permit_package` (ISO_21597_ICDD)
- **Lifecycle Status:** **6** containers / **10** revisions (**83.3%** `Published`); **1** cross-CDE migrations reconciled.
- **Coordination & Quality:** **2** open BCF issues (of 3); **1** sibling `haparchida-*` metadata corrections applied; **1** unresolved discrepancies flagged.

## Lifecycle & CDE Lineage
```mermaid
flowchart LR
    S0["cde_fixture_a_thinkproject_de (tabular: 5)"] --> SPINE["PRJ01 Canonical Spine"]
    S1["cde_fixture_b_dalux_site (tabular: 2)"] --> SPINE["PRJ01 Canonical Spine"]
    S2["cde_folder_iso19650_folder (folder_iso19650: 1)"] --> SPINE["PRJ01 Canonical Spine"]
    S3["cde_opencde_fixture_d_opencde_snapshot (opencde_api: 2)"] --> SPINE["PRJ01 Canonical Spine"]
    S4["bcf_fixture_c_issues (bcf_xml: 2)"] --> SPINE["PRJ01 Canonical Spine"]
    S5["icdd_fixture_d_permit_package (icdd: 1)"] --> SPINE["PRJ01 Canonical Spine"]
    SPINE --> DBL["DBL Project DNA & Controlling"]
```

## Discipline KPIs & Bottlenecks

| Discipline | Containers | Revisions | Published | Rejections | Churn % | Avg Review (d) | Open BCF |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ARC` | 3 | 6 | 3 | 1 | 16.7% | 2.58 | 1 |
| `FIR` | 1 | 2 | 1 | 0 | 0.0% | 4.0 | 0 |
| `MEP` | 1 | 1 | 0 | 1 | 100.0% | 11.0 | 1 |
| `STR` | 1 | 1 | 1 | 0 | 0.0% | 3.33 | 0 |

## Delivery Controlling Summary (`hoai_lp1_lp9`)

| Gate | Phase | Required State | Completeness |
| :--- | :--- | :--- | ---: |
| `LP3_ENTWURF` | LP3 | `Shared` | 0.0% |
| `LP4_GENEHMIGUNG` | LP4 | `Published` | 50.0% |
| `LP5_AUSFUEHRUNG` | LP5 | `Published` | 66.7% |
| `LP6_LP8_BAU` | LP6 | `Published` | 50.0% |
| `LP9_DBL_HANDOVER` | LP9 | `Published` | 0.0% |

## BCF Issues by Source

One row per issue record. A topic reported by two sources appears twice, once per source.

| Topic | Title | Status | Priority | Source | Adapter | Containers |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `11111111-1111-1111-1111-111111111111` | Duct clashes with structural beam in Level 01 | Open | High | `bcf_fixture_c_issues` | bcf_xml | `PRJ01-MEP-B1-01-DR-M-0201` |
| `22222222-2222-2222-2222-222222222222` | Upgrade corridor door to T30-RS | Closed | Normal | `bcf_fixture_c_issues` | bcf_xml | `PRJ01-ARC-B1-01-DR-A-0101` |
| `33333333-3333-3333-3333-333333333333` | Verify exit stair width in ARC IFC model | Open | Medium | `cde_opencde_fixture_d_opencde_snapshot` | opencde_api | `PRJ01-ARC-B1-XX-M3-A-0001` |

## Flagged Metadata Discrepancies (Non-Silent Audit)

| Container | Type | CDE Value | Other Source Value | Source |
| :--- | :--- | :--- | :--- | :--- |
| `PRJ01-ARC-B1-01-DR-A-0101` | `status_mismatch_register_vs_plankopf` | `Published (revision C01)` | `WIP (Vorabzug)` | `haparchida-vectorpdf-json:vectorpdf/PRJ01-ARC-B1-01-DR-A-0101_C01.json` |

## Unmapped / Not Normalized Vendor Columns, and Why

| CDE Source | Profile | Unmapped Columns Preserved in `unmapped_vendor_fields` |
| :--- | :--- | :--- |
| `cde_fixture_a_thinkproject_de` | `thinkproject_de` | `TP_Custom_Bauteil` |
| `cde_fixture_b_dalux_site` | `dalux_en` | `Dalux_Zone` |
| `cde_folder_iso19650_folder` | `iso19650_folder_tree` | _None (100% mapped)_ |
| `cde_opencde_fixture_d_opencde_snapshot` | `buildingSMART_openCDE_v1` | `opencde_origin` |
| `bcf_fixture_c_issues` | `buildingSMART_BCF_XML` | _None (100% mapped)_ |
| `icdd_fixture_d_permit_package` | `ISO_21597_ICDD` | _None (100% mapped)_ |
