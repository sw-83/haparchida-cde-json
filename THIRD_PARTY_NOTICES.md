# Third-Party Notices

`haparchida-cde-json` is licensed under the **Apache License, Version 2.0** (see [LICENSE](./LICENSE)).

## Runtime Dependencies
- **Python Standard Library** (`csv`, `json`, `sqlite3`, `zipfile`, `xml.etree.ElementTree`, `hashlib`, `urllib.request`, `pathlib`, `re`, `datetime`) — Python Software Foundation License.
- **PyYAML** (`yaml`) — MIT License. Used for declarative CDE vendor mapping profiles and ISO 19650 / HOAI / RIBA / DBL phase-gate templates. URL: `https://github.com/yaml/pyyaml`.
- **openpyxl** *(optional extra `[xlsx]`)* — MIT License. Used only when ingesting `.xlsx` CDE *Planlisten* exports. URL: `https://foss.heptapod.net/openpyxl/openpyxl`.
- **Model Context Protocol Python SDK (`mcp`)** *(optional extra `[mcp]`)* — MIT License. Used only when launching the optional local read-only stdio MCP server (`cde_json/mcp_server.py`). URL: `https://github.com/modelcontextprotocol/python-sdk`.

## Open Standards & Specifications Referenced
- **DIN EN ISO 19650-1 / 19650-4** — Information management using Building Information Modelling (BIM), container lifecycle states (`WIP`, `Shared`, `Published`, `Archived`), and suitability codes (`S0–S7`, `A1–A9`, `B1–B9`, `CR`).
- **DIN SPEC 91391-1 / 91391-2** — Common Data Environments (CDE) for BIM projects (functional modules and open data exchange).
- **buildingSMART openCDE Documents API & BCF API / BCF-XML 2.0–3.0** — Vendor-neutral CDE document, version, and issue exchange specifications.
- **ISO 21597-1 / 21597-2 (ICDD)** — Information Container for Linked Document Delivery (`Container`, `Linkset`, `ExtendedLinkset` namespaces).
- **EN 17412 / ISO 7817 (LOIN)** — Level of Information Need. The `loin_level` text of a delivery plan is carried through; LOIN requirements are not checked.

## Test & Benchmark Data
All fixtures in `tests/` and example outputs in `examples/` are **100% synthetic** and contain zero real client, building, or personal CDE data.

Open datasets used for the recorded test run in `docs/test-results.md` (not included in this repository):
- **Duplex Apartment** — Attribution: BSI (2020) "Duplex Apartment Test Files," buildingSMART International. URL: `https://github.com/buildingsmart-community/Community-Sample-Test-Files`; License: `CC-BY-4.0`. Changes made: a CDE register, folder tree, BCF, ICDD and OpenCDE files were derived from its COBie document list and IFC model; the derived files are not included either.
- **Schependomlaan** — © the original owners (Hendriks Bouw en Ontwikkeling, ROOT bv, Eindhoven University of Technology). URL: `https://github.com/openBIMstandards/Archive-DataSetSchependomlaan`; DOI: `https://doi.org/10.17605/OSF.IO/NE2YU`; License: `CC-BY-4.0`. Its BCF file was read unchanged.
