# Benchmark Report — `haparchida-cde-json` (Native `openCDE` Conformance & Scale)

> **Primary Benchmark Target (QOC-2):** Native buildingSMART **openCDE Documents API + BCF API** payload (Oraskari et al., 2022; Höltgen et al., 2021) with synthetic BCF issues (Kandler et al., 2025).

| Metric | Measured Value |
| :--- | ---: |
| Synthetic Containers | 1,000 |
| Synthetic Revisions | 3,000 |
| Synthetic BCF Issues | 200 |
| Input openCDE Snapshot Size | 1867.3 KB |
| End-to-End Pipeline Runtime (JSON + Ledger + SQLite + Graph + KPIs + Chunks) | **0.49 s** |
| `00_Project_Overview.md` Executive Briefing Size | 2.1 KB (903.7x compression) |
| `bm01.dna.json` (DBL Project DNA) Size | 0.7 KB |
| `00_project_manifest.json` Size | 1.3 KB |
| Graph Nodes / Edges | 4407 / 10405 |
| Append-Only Lifecycle Events Recorded | 6267 |
