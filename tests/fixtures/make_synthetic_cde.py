# SPDX-License-Identifier: Apache-2.0
"""100% synthetic multi-CDE + BCF + native openCDE + ICDD + sibling-manifest fixture generator.

Inspired by Kandler, Brötzmann & Rüppel (2025, 10.17868/STRATH.00093270) for zero-PII AEC test data.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import zipfile


def _sha(tag: str) -> str:
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()


def build_synthetic_corpus(base_dir: str | Path) -> dict[str, Path]:
    """Create Fixtures A-D under base_dir and return a dict of fixture paths."""
    root = Path(base_dir)
    root.mkdir(parents=True, exist_ok=True)

    sha_arc_l1_p2 = _sha("PRJ01-ARC-B1-01-DR-A-0101_P02")
    sha_arc_l1_c1 = _sha("PRJ01-ARC-B1-01-DR-A-0101_C01")
    sha_str_ifc = _sha("PRJ01-STR-B1-XX-M3-S-0001_C01")
    sha_mep_l1 = _sha("PRJ01-MEP-B1-01-DR-M-0201_P01")
    permit_pdf_bytes = b"%PDF-1.4 synthetic permit payload"
    sha_fir_permit = hashlib.sha256(permit_pdf_bytes).hexdigest()

    # Fixture A: Thinkproject German CSV (semicolon delimiter, UTF-8-BOM, German dates, unmapped custom column)
    fix_a = root / "fixture_a_thinkproject_de.csv"
    csv_lines = [
        "Plannummer;Planbezeichnung;Dateiname;Index;Status;Eignungscode;Fachbereich;Planart;Leistungsphase;Geschoss;SHA256;Eingangsdatum;Prüfdatum;Freigabedatum;Verfasser;Prüfer;Freigeber;Prüfergebnis;Bemerkung;TP_Custom_Bauteil",
        f"PRJ01-ARC-B1-01-DR-A-0101;Grundriss 1. OG;PRJ01-ARC-B1-01-DR-A-0101_P01.pdf;P01;Vorabzug;S0;Architektur;Grundriss;LP5;01.OG;{_sha('arc_p01')};05.04.2026;;;Studio Alpha;;;Draft;Erstausgabe;Bauteil_A",
        f"PRJ01-ARC-B1-01-DR-A-0101;Grundriss 1. OG;PRJ01-ARC-B1-01-DR-A-0101_P02.pdf;P02;Zur Prüfung;S3;Architektur;Grundriss;LP5;01.OG;{sha_arc_l1_p2};12.04.2026;16.04.2026;;Studio Alpha;PM Beta;;Rejected;Brandschutztür T30-RS fehlt;Bauteil_A",
        f"PRJ01-ARC-B1-01-DR-A-0101;Grundriss 1. OG;PRJ01-ARC-B1-01-DR-A-0101_C01.pdf;C01;Freigegeben;A1;Architektur;Grundriss;LP5;01.OG;{sha_arc_l1_c1};20.04.2026;22.04.2026;23.04.2026;Studio Alpha;PM Beta;Client Gamma;Approved;Ausführungsreif;Bauteil_A",
        f"PRJ01-MEP-B1-01-DR-M-0201;Lüftung 1. OG;PRJ01-MEP-B1-01-DR-M-0201_P01.pdf;P01;Zur Prüfung;S3;TGA;Grundriss;LP5;01.OG;{sha_mep_l1};14.04.2026;25.04.2026;;Ingenieure Delta;PM Beta;;Rejected;Kollision mit Unterzug;Bauteil_A",
        f"PRJ01-FIR-B1-XX-RP-F-0001;Brandschutzkonzept;PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf;C01;Freigegeben;A1;;Gutachten;LP4;XX;{sha_fir_permit};01.03.2026;04.03.2026;05.03.2026;BrandSafe Epsilon;PM Beta;Authority Zeta;Approved;Baugenehmigung erteilt;Bauteil_A",
    ]
    fix_a.write_bytes(("\n".join(csv_lines) + "\n").encode("utf-8-sig"))

    # Fixture B: Construction CDE (Dalux English XLSX) — handover where ARC plan has a RENAMED ID but identical SHA-256!
    fix_b = root / "fixture_b_dalux_site.xlsx"
    import openpyxl  # type: ignore

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(
        [
            "File ID", "Title", "File name", "Version", "File area", "Suitability",
            "Discipline", "Content type", "Phase", "Building level", "SHA256",
            "Uploaded", "Approved", "Uploaded by", "Approved by", "Dalux_Zone",
        ]
    )
    ws.append(
        [
            "SITE-ARC-0101", "Floor Plan Level 01 (Site Copy)", "SITE-ARC-0101_C01.pdf", "C01",
            "Published files", "A1", "Architecture", "Drawing", "LP6", "01.OG",
            sha_arc_l1_c1, "2026-05-02T10:00:00Z", "2026-05-03T12:00:00Z",
            "GC Omega", "Site Manager Psi", "Zone_North",
        ]
    )
    ws.append(
        [
            "PRJ01-STR-B1-XX-M3-S-0001", "Structural BIM Model", "PRJ01-STR-B1-XX-M3-S-0001_C01.ifc", "C01",
            # Discipline AND Content type are blank on purpose: discipline is inferred from the ISO 19650 ID
            # at ingestion, while the still-missing document_type must be backfilled by haparchida-ifc-json.
            "Published files", "A1", "", "", "LP5", "XX",
            sha_str_ifc, "2026-04-18T08:00:00Z", "2026-04-21T16:00:00Z",
            "StructWorks Kappa", "PM Beta", "Zone_All",
        ]
    )
    wb.save(fix_b)

    # Fixture C: Synthetic BCF-XML (.bcfzip) pack with 2 issues (1 Open, 1 Closed) referencing IFC GUID & container
    fix_c = root / "fixture_c_issues.bcfzip"
    topic_open = "11111111-1111-1111-1111-111111111111"
    topic_closed = "22222222-2222-2222-2222-222222222222"
    with zipfile.ZipFile(fix_c, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bcf.version", '<?xml version="1.0" encoding="UTF-8"?><Version VersionId="2.1"/>')
        zf.writestr(
            f"{topic_open}/markup.bcf",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<Markup>
  <Topic Guid="{topic_open}" TopicType="Clash" TopicStatus="Open">
    <Title>Duct clashes with structural beam in Level 01</Title>
    <Priority>High</Priority>
    <Stage>LP5</Stage>
    <CreationDate>2026-04-15T10:00:00Z</CreationDate>
    <CreationAuthor>pm.beta@example.org</CreationAuthor>
    <AssignedTo>mep.delta@example.org</AssignedTo>
    <Description>HVAC duct crosses beam near Grid C/4.</Description>
    <Labels>MEP</Labels>
    <Labels>FireSafety</Labels>
    <DocumentReference Guid="PRJ01-MEP-B1-01-DR-M-0201"/>
  </Topic>
  <Comment Guid="c1">
    <Date>2026-04-16T11:30:00Z</Date>
    <Author>mep.delta@example.org</Author>
    <Comment>Re-routing duct by 150 mm, awaiting structural check.</Comment>
  </Comment>
</Markup>""",
        )
        zf.writestr(
            f"{topic_open}/viewpoint.bcfv",
            """<?xml version="1.0" encoding="UTF-8"?>
<VisualizationInfo>
  <Components>
    <Selection>
      <Component IfcGuid="2O2Fr$t4X7Zf8NOew3FLOH"/>
    </Selection>
  </Components>
</VisualizationInfo>""",
        )
        zf.writestr(
            f"{topic_closed}/markup.bcf",
            f"""<?xml version="1.0" encoding="UTF-8"?>
<Markup>
  <Topic Guid="{topic_closed}" TopicType="Compliance" TopicStatus="Closed">
    <Title>Upgrade corridor door to T30-RS</Title>
    <Priority>Normal</Priority>
    <Stage>LP5</Stage>
    <CreationDate>2026-04-13T09:00:00Z</CreationDate>
    <ModifiedDate>2026-04-20T14:00:00Z</ModifiedDate>
    <CreationAuthor>fire.epsilon@example.org</CreationAuthor>
    <AssignedTo>arc.alpha@example.org</AssignedTo>
    <Description>Corridor door 1.04 updated to T30-RS per BSK-2026-04.</Description>
    <DocumentReference Guid="PRJ01-ARC-B1-01-DR-A-0101"/>
  </Topic>
</Markup>""",
        )

    # Fixture D1: Native buildingSMART openCDE Documents + BCF API JSON Snapshot
    fix_opencde = root / "fixture_d_opencde_snapshot.json"
    opencde_payload = {
        "opencde_version": "1.0",
        "project_id": "PRJ01",
        "documents": [
            {
                "document_id": "PRJ01-ARC-B1-XX-M3-A-0001",
                "version_id": "v-arc-001",
                "version_number": "C01",
                "title": "Architectural BIM Model",
                "creation_date": "2026-04-19T09:00:00Z",
                "creation_author": "Studio Alpha",
                "file_description": {
                    "name": "PRJ01-ARC-B1-XX-M3-A-0001_C01.ifc",
                    "size_in_bytes": 18432000,
                    "sha256": _sha("PRJ01-ARC-B1-XX-M3-A-0001_C01"),
                },
                "document_metadata": [
                    {"name": "status", "value": "Published"},
                    {"name": "suitability", "value": "A1"},
                    {"name": "discipline", "value": "ARC"},
                    {"name": "phase", "value": "LP5"},
                    {"name": "document_type", "value": "BIM_IFC"},
                    {"name": "approval_date", "value": "2026-04-21T15:00:00Z"},
                    {"name": "approver", "value": "Client Gamma"},
                    {"name": "openCDE_Origin", "value": "native_api_benchmark"},
                ],
            }
        ],
        "bcf_topics": [
            {
                "guid": "33333333-3333-3333-3333-333333333333",
                "title": "Verify exit stair width in ARC IFC model",
                "topic_status": "Open",
                "priority": "Medium",
                "stage": "LP5",
                "creation_date": "2026-04-20T08:00:00Z",
                "creation_author": "BrandSafe Epsilon",
                "assigned_to": "Studio Alpha",
                "linked_container_ids": ["PRJ01-ARC-B1-XX-M3-A-0001"],
                "affected_ifc_guids": ["3xyzStairGuid00000001"],
            }
        ],
    }
    fix_opencde.write_text(json.dumps(opencde_payload, indent=2), encoding="utf-8")

    # Fixture D2: ISO 21597 ICDD (.icdd) mini-container
    fix_icdd = root / "fixture_d_permit_package.icdd"
    with zipfile.ZipFile(fix_icdd, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "index.rdf",
            """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:ct="https://standards.iso.org/iso/21597/-1/ed-1/en/Container#">
  <ct:InternalDocument rdf:about="#PRJ01-FIR-B1-XX-RP-F-0001">
    <ct:name>Fire Safety Concept Permit</ct:name>
    <ct:filename>PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf</ct:filename>
    <ct:versionID>C01</ct:versionID>
    <ct:description>Published</ct:description>
  </ct:InternalDocument>
</rdf:RDF>""",
        )
        zf.writestr(
            "Payload triples/permit_links.rdf",
            """<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:ls="https://standards.iso.org/iso/21597/-1/ed-1/en/Linkset#">
  <ls:BinaryLink rdf:about="#link_permit_arc">
    <ls:hasLinkElement rdf:resource="#PRJ01-FIR-B1-XX-RP-F-0001"/>
    <ls:hasLinkElement rdf:resource="#PRJ01-ARC-B1-01-DR-A-0101"/>
  </ls:BinaryLink>
</rdf:RDF>""",
        )
        zf.writestr("Payload documents/PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf", permit_pdf_bytes)

    # Fixture D3: sibling haparchida-* workspace in the shapes the published converters really write
    # (ifc-json 0.2.0 manifest, vectorpdf-json 0.1.0 record, pdf-markdown 0.9.0 catalog row, outlook-markdown 0.9.1 note)
    sibling_ws = root / "sibling_workspace"
    (sibling_ws / "vectorpdf").mkdir(parents=True, exist_ok=True)
    (sibling_ws / "ifc").mkdir(parents=True, exist_ok=True)
    (sibling_ws / "pdf_md").mkdir(parents=True, exist_ok=True)
    (sibling_ws / "outlook").mkdir(parents=True, exist_ok=True)

    # VectorPDF output: intentional status mismatch (register C01 = Freigegeben/Published, title block = Vorabzug)
    (sibling_ws / "vectorpdf" / "PRJ01-ARC-B1-01-DR-A-0101_C01.json").write_text(
        json.dumps(
            {
                "schema": "vectorpdf.drawing/1",
                "doc_id": sha_arc_l1_c1[:12],
                "sha256": sha_arc_l1_c1,
                "source_filename": "PRJ01-ARC-B1-01-DR-A-0101_C01.pdf",
                "logical_plan_candidate": "PRJ01-ARC-B1-01-DR-A-0101",
                "pages": [
                    {
                        "page_number": 1,
                        "plankopf": {
                            "fields": {"plan_id": "PRJ01-ARC-B1-01-DR-A-0101", "revision": "C01", "status": "Vorabzug"},
                        },
                    }
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # IFC-JSON output: backfills the missing document_type="BIM_IFC" on PRJ01-STR-B1-XX-M3-S-0001
    # (its discipline "STR" is already inferred from the ISO 19650 ID, so only document_type is corrected).
    (sibling_ws / "ifc" / "00_manifest.json").write_text(
        json.dumps(
            {
                "format": "haparchida-ifc-manifest",
                "format_version": "0.2.0",
                "source": {"filename": "PRJ01-STR-B1-XX-M3-S-0001_C01.ifc", "sha256": sha_str_ifc, "schema": "IFC4"},
                "vocabulary": {"ifc_class_counts": {"IfcWall": 42, "IfcBeam": 18, "IfcSlab": 6}},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # PDF-Markdown catalog: links fire-safety permit report
    (sibling_ws / "pdf_md" / "catalog.jsonl").write_text(
        json.dumps(
            {
                "slug": "prj01-fir-b1-xx-rp-f-0001-c01",
                "doc_id": sha_fir_permit[:12],
                "title": "Brandschutzkonzept",
                "source": "PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf",
                "sha256": sha_fir_permit,
                "note": "prj01-fir-b1-xx-rp-f-0001-c01/prj01-fir-b1-xx-rp-f-0001-c01.md",
                "record": "prj01-fir-b1-xx-rp-f-0001-c01/prj01-fir-b1-xx-rp-f-0001-c01.json",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    # Outlook-Markdown note: links email thread to ARC plan
    (sibling_ws / "outlook" / "20260422_140000_Release_Approval_PRJ01.md").write_text(
        """---
subject: "RE: Release Approval PRJ01-ARC-B1-01-DR-A-0101"
from: "Client Gamma"
date: "2026-04-22"
thread: "[[Release Approval LP5]]"
attachments: ["PRJ01-ARC-B1-01-DR-A-0101_C01.pdf (420 KB)"]
tags: ["outlook", "work"]
---
Approved for execution release.
""",
        encoding="utf-8",
    )

    # Fixture E: Local ISO 19650 folder tree
    fix_folder = root / "iso19650_folder"
    (fix_folder / "03_Published").mkdir(parents=True, exist_ok=True)
    (fix_folder / "03_Published" / "PRJ01-ARC-B1-02-DR-A-0102_C01.pdf").write_bytes(b"%PDF-1.4 synthetic level 02 plan")

    return {
        "thinkproject_csv": fix_a,
        "dalux_xlsx": fix_b,
        "bcf_zip": fix_c,
        "opencde_json": fix_opencde,
        "icdd_zip": fix_icdd,
        "sibling_workspace": sibling_ws,
        "iso19650_folder": fix_folder,
    }
