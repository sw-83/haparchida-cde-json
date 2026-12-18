# haparchida-cde-json: test results on an open building dataset

This page records one test run of `haparchida-cde-json` on openly licensed building data and on CDE inputs derived from it. It lists what was run, what came out, and what the run does not show. The data and the outputs are not part of this repository.

- **Date:** first run 2026-12-11; the conversion, history and profile runs were repeated on 2026-12-15 with the release code. The MCP server section is from 2026-12-11, after the fixes listed below, and was not repeated.
- **Version:** `haparchida-cde-json` 0.2.0
- **Repeated:** 2026-12-16 with the release code of 0.3.0. All conversion, history and profile commands ended with the expected exit code. The cards differ from 0.2.0 in two points: the time of a file on the disk is no longer an upload date, and three documents now have the status `unknown` instead of none. The tables below are from the run with 0.2.0.
- **Environment:** macOS 27.2, Python 3.13.11, PyYAML, `mcp` 1.30.0 for the MCP server. Times are wall-clock times on one laptop.

## Datasets

| Building | Used for | Licence | Attribution |
| :--- | :--- | :--- | :--- |
| Duplex Apartment | COBie `Document` sheet (48 rows), IFC models, product PDFs | CC BY 4.0 | BSI (2020) "Duplex Apartment Test Files," buildingSMART International. <https://github.com/buildingsmart-community/Community-Sample-Test-Files> |
| Schependomlaan | BCF 2.0 file with 6 topics from a model check | CC BY 4.0 | Schependomlaan dataset, TU Eindhoven, DOI [10.17605/OSF.IO/NE2YU](https://doi.org/10.17605/OSF.IO/NE2YU). <https://github.com/openBIMstandards/Archive-DataSetSchependomlaan> |

The Duplex has no CDE export, so CDE inputs were **derived** from it for this run (changed works of the CC BY source):

- a register CSV with ISO 19650 container IDs (56 rows): 3 drawing sheets (one in two revisions), 5 IFC models, and the 48 COBie documents with their file names as COBie lists them;
- an older register in which one drawing still has a pre-ISO ID, and an ID map that renames it;
- a folder export (`Archived`, `Shared`, `Published`) with the sheets and one model;
- an openCDE Documents snapshot (3 documents and 3 BCF topics), a BCF 2.1 file with the same 3 topics on real Duplex element GUIDs, and an ICDD container that links two product documents to the model;
- one planted disagreement: the register says drawing `…-0102` is Published A1, while its title block says Shared S2.

The COBie e-mail column (`CreatedBy`) was left out of the derived register.

## How to repeat it

```bash
cde-json convert --project-id DUP --project-name "Duplex Apartment" \
  --register register.csv:iso19650_generic --register register_previous.csv:iso19650_generic \
  --folder cde-folder --opencde opencde_snapshot.json --bcf model-check.bcfzip \
  --icdd handover.icdd --id-map id_map.yaml --phase-template iso19650_gates --profile jsonld-icdd --out out/full
cde-json convert ... --anonymize --anon-salt <salt> --out out/anonymized
cde-json convert --project-id DUP --register register.csv --link-workspace <project folder> --out out/linked
cde-json history --history-dir out/full/_history --container-id DUP-ARC-ZZ-01-DR-A-0101
cde-json profiles
```

## Results: conversion

| Run | Containers | Revisions | Events | Links | BCF issues | Discrepancies | Warnings | Time |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| all sources (`--profile jsonld-icdd`, `--phase-template iso19650_gates`) | 55 | 67 | 136 | 9 | 6 | 0 | 1 | 0.5 s |
| the same with `--anonymize --anon-salt` | 55 | 67 | 136 | 9 | 6 | 0 | 0 | 0.4 s |
| register only, `--profile compact` | 55 | 56 | 111 | 1 | 0 | 0 | 1 | 0.3 s |
| `--phase-template hoai_lp1_lp9`, `dbl_handover` | 55 | 56 | 111 | 1 | 0 | 0 | 1 | 0.3 s |
| folder only | 3 | 4 | 7 | 1 | 0 | 0 | 1 | 0.3 s |
| Schependomlaan BCF only | 0 | 0 | 6 | 21 | 6 | 0 | 1 | 0.3 s |
| `--link-workspace` (see below) | 55 | 56 | 111 | 59 | 0 | 2 | 1 | 1.0 s |
| no inputs | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0.3 s |

The one warning is the same in every run without a salt: "no --anon-salt given: actor hashes omitted".

What the full run shows:

- **Six sources** were read: two registers (56 and 1 records), the folder (4), the openCDE snapshot (6), the BCF file (3) and the ICDD container (3).
- **ID migration:** the pre-ISO ID `DUPLEX-A-101` was merged into `DUP-ARC-ZZ-01-DR-A-0101` (`migrated_from_ids`, one `MIGRATED_FROM` link and one `cde_migrated` event).
- **Current state:** drawing `…-0101` is at revision P02, Shared; 54 of 55 containers are Published (`published_pct` 98.2).
- **Links:** 3 `ICDD_BINARYLINK`, 2 `TRACKS_ISSUE`, 2 `AFFECTS_IFC_ELEMENT`, 1 `MIGRATED_FROM`, 1 `SUPERSEDES`. The BCF 2.1 topics that point to a file name were linked to the container of that file.
- **Uniqueness:** every event ID and every (source, target, relation) link is unique in every output.
- **Issue records by source (2026-12-13):** the 3 topics come from two sources (the BCF file and the openCDE snapshot), so there are 6 issue records. Each keeps its source: 6 RAG chunks with their own IDs (`DUP:bcf:<source>:<topic>`), 6 `BcfIssue` graph nodes joined by 3 `SAME_TOPIC` edges, and one row per record in the overview table "BCF Issues by Source". The table shows what a merge would have hidden: for the smoke-detector topic the BCF record names its container and the openCDE record does not. The KPIs still count each topic once (`open_bcf_issues: 2`).
- **Anonymization:** the two actor values of the register are in the full output and in none of the anonymized one.

## Results: `--link-workspace`

The register was converted again with `--link-workspace` pointing at a project folder that held the outputs of ifc-json, vectorpdf-json, pdf-markdown and five e-mail notes in the outlook-markdown format (four of them written for this test).

| Sibling | Links | What was linked |
| :--- | ---: | :--- |
| vectorpdf-json | 5 | 3 `LINKS_ARTIFACT` (each sheet to its drawing container) and 2 `CONTRADICTS_METADATA` (the two status discrepancies below) |
| pdf-markdown | 44 | product documents to their COBie containers |
| outlook-markdown | 4 | two notes by the container ID in the subject; one handover note to two documents by attachment file name |
| ifc-json | 5 | each of the five models to its model container |

Two title-block statuses differ from the register and were listed as discrepancies: the planted one on `…-0102` (Published in the register, Shared S2 on the sheet), and revision P01 of `…-0101` (Archived in the register, Shared S2 printed on the sheet when it was issued).

## Results: MCP server

`cde-json mcp --output-dir out/full` was started over stdio and each of its 5 tools was called once: `get_project_manifest`, `query_containers`, `get_container_lineage`, `get_lifecycle_kpis` (`open_bcf_issues: 2`, `total_containers: 55`, `total_revisions: 67`), `trace_artifact_context`. None returned an error.

## Defects found and fixed in this run

Each fix has an automated test in `tests/test_end_to_end.py`; the results above are from after the fixes.

| Symptom | Fix | Test |
| :--- | :--- | :--- |
| a malformed `index.rdf` in an ICDD container stopped the run | reported as a warning, the run goes on | `test_malformed_icdd_index_is_a_warning_not_a_crash` |
| BCF 2.1 topics were linked to the reference's own GUID, not to the drawing | the referenced file name is used and resolved to its container | `test_bcf21_document_reference_resolves_to_container_by_file_name` |
| two COBie documents with the same file in one register became one container | the hash merge of renamed IDs applies only across sources | `test_same_file_twice_in_one_register_stays_two_containers`, `test_same_file_across_handovers_still_merges` |
| the same BCF topic from the BCF file and the openCDE snapshot was counted twice (`open_bcf_issues: 4`) and gave duplicate events and links | counted, evented and linked once per topic GUID; one issue record per source is kept | `test_same_topic_from_bcf_and_opencde_counts_once` |
| the same revision from two sources gave duplicate `status_changed` IDs, and a later folder scan gave a backward link "P01 supersedes P02" | the source is part of the event ID; the revision chain follows first appearance | `test_same_revision_chain_from_two_sources_has_unique_events_and_links` |

Found in the repeat run of 2026-12-15: the six Schependomlaan topics (BCF 2.0) had lost their 21 links to model elements, because a later change read only the `<Selection>` element of BCF 2.1 and 3.0. The reader now accepts both layouts (test `test_bcf20_components_without_selection_element_are_linked` in `tests/test_prerelease_fixes.py`); the table above is from after this fix.

## Limits

- One building with derived CDE inputs written for this test; real CDE exports (ACC, Thinkproject, Dalux and others) have more columns, other status vocabularies and other naming errors.
- The COBie file names differ from the files on disk in letter case for most rows, and three files are listed twice; the run kept them as COBie has them.
- The live openCDE API client was not called; only snapshots were read.
- One run on one machine (macOS). Windows and Linux were not tested in this run.
