# Benchmark Report — `haparchida-cde-json` (openCDE input at scale)

Synthetic buildingSMART openCDE Documents API and BCF API input, converted with `haparchida-cde-json` 0.2.0 on 2026-12-15. It measures speed and size, not conformance with a standard.

| Metric | Measured Value |
| :--- | ---: |
| Synthetic Containers | 1,000 |
| Synthetic Revisions | 3,000 |
| Synthetic BCF Issues | 200 |
| Input openCDE Snapshot Size | 1867.3 KB |
| End-to-End Pipeline Runtime (JSON + Ledger + SQLite + Graph + KPIs + Chunks) | **2.08 s** |
| `00_Project_Overview.md` Executive Briefing Size | 31.8 KB (58.6x compression) |
| `bm01.dna.json` (DBL Project DNA) Size | 0.7 KB |
| `00_project_manifest.json` Size | 1.5 KB |
| Graph Nodes / Edges | 4407 / 10605 |
| Append-Only Lifecycle Events Recorded | 6267 |
