# SPDX-License-Identifier: Apache-2.0
"""Comprehensive Phase 1-6 + regression test suite for haparchida-cde-json."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest

import yaml

from cde_json.cli import main as cli_main, parse_register_arg
from cde_json.ledger import read_history_summary
from cde_json.mcp_server import CdeReadOnlyBackend
from cde_json.normalize import infer_discipline_from_container_id, normalize_iso19650_status
from cde_json.pipeline import run_pipeline
from tests.fixtures.make_synthetic_cde import build_synthetic_corpus


class TestHaparchidaCdeJsonEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.fixtures = build_synthetic_corpus(self.tmp_path / "fixtures")
        self.out_dir = self.tmp_path / "output"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_full(self, out_dir: Path, anonymize: bool = False, project_name: str = "Synthetic Civic Building") -> dict:
        return run_pipeline(
            project_id="PRJ01",
            project_name=project_name,
            out_dir=out_dir,
            registers=[
                (str(self.fixtures["thinkproject_csv"]), "thinkproject_de"),
                (str(self.fixtures["dalux_xlsx"]), "dalux_en"),
            ],
            folders=[str(self.fixtures["iso19650_folder"])],
            opencde_files=[str(self.fixtures["opencde_json"])],
            bcf_files=[str(self.fixtures["bcf_zip"])],
            icdd_files=[str(self.fixtures["icdd_zip"])],
            link_workspace=str(self.fixtures["sibling_workspace"]),
            phase_template="hoai_lp1_lp9",
            emit_jsonld=True,
            anonymize=anonymize,
            generated_at="2026-12-06T12:00:00Z",
        )

    def test_full_pipeline_reconciliation_federation_and_outputs(self) -> None:
        res = self._run_full(self.out_dir)
        cde_data = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        manifest = json.loads(Path(res["files"]["manifest"]).read_text(encoding="utf-8"))
        dna = json.loads(Path(res["files"]["dna_json"]).read_text(encoding="utf-8"))
        jsonld = json.loads(Path(res["files"]["jsonld_icdd"]).read_text(encoding="utf-8"))

        # Phase 1: Zero-drop column conservation + no leaked mapped keys in openCDE
        tp_audit = next(a for a in manifest["column_conservation_audit"] if a["vendor_profile"] == "thinkproject_de")
        self.assertIn("TP_Custom_Bauteil", tp_audit["unmapped_columns"])
        oc_audit = next(a for a in manifest["column_conservation_audit"] if a["vendor_profile"] == "buildingSMART_openCDE_v1")
        self.assertNotIn("approver", oc_audit["unmapped_columns"])
        self.assertIn("opencde_origin", oc_audit["unmapped_columns"])

        # Regression Bug #1 & #3: 03_Published folder -> Published, no bogus 'ARC' stakeholder, FIR inferred from ISO 19650 ID
        by_id = {c["container_id"]: c for c in cde_data["containers"]}
        self.assertEqual(by_id["PRJ01-ARC-B1-02-DR-A-0102"]["current_status"], "Published")
        self.assertNotIn("ARC", manifest["discovered_vocabulary"]["stakeholders"])
        fir_doc = by_id["PRJ01-FIR-B1-XX-RP-F-0001"]
        self.assertEqual(fir_doc["discipline"], "FIR")
        # Regression Bug #2: undated ICDD record must NOT blank out Thinkproject LP4 phase or A1 suitability!
        self.assertEqual(fir_doc["current_phase"], "LP4")
        self.assertEqual(fir_doc["current_suitability"], "A1")

        # Phase 2: Multi-CDE handover reconciliation via SHA-256 (SITE-ARC-0101 -> PRJ01-ARC-B1-01-DR-A-0101)
        self.assertIn("PRJ01-ARC-B1-01-DR-A-0101", by_id)
        self.assertNotIn("SITE-ARC-0101", by_id)
        arc_l1 = by_id["PRJ01-ARC-B1-01-DR-A-0101"]
        self.assertIn("SITE-ARC-0101", arc_l1["migrated_from_ids"])
        self.assertEqual(len(arc_l1["revisions"]), 4)

        # Regression Bug #4: Advancing ARC plan to LP6 must NOT erase LP5 gate completion!
        gates_by_id = {g["gate_id"]: g for g in res["controlling"]["gates"]}
        lp5_arc = next(d for d in gates_by_id["LP5_AUSFUEHRUNG"]["disciplines"] if d["discipline"] == "ARC")
        self.assertEqual(lp5_arc["state"], "PASS")
        self.assertGreaterEqual(lp5_arc["ready_containers"], 2)  # both ARC BIM model & ARC L1 plan in LP5
        lp4_fir = next(d for d in gates_by_id["LP4_GENEHMIGUNG"]["disciplines"] if d["discipline"] == "FIR")
        self.assertEqual(lp4_fir["state"], "PASS")

        # Phase 3 & Regression Bug #6: Valid URL-encoded JSON-LD IRIs (no raw '$' or spaces in @id)
        self.assertIn("@context", jsonld)
        for node in jsonld["@graph"]:
            for elem in node.get("ls:hasLinkElement", []):
                iri = elem["ls:hasDocument"]["@id"]
                self.assertNotIn(" ", iri)
                self.assertNotIn("$", iri)

        # Phase 4 & Regression Bug #9: Sibling metadata correction + revision-level artifact links + event logged
        str_model = by_id["PRJ01-STR-B1-XX-M3-S-0001"]
        self.assertEqual(str_model["discipline"], "STR")
        # discipline is inferred from the ID (no correction needed); the blank document_type is backfilled with provenance
        self.assertEqual(str_model["document_type"], "BIM_IFC")
        self.assertTrue(
            any(
                corr["source_converter"] == "haparchida-ifc-json"
                and corr["field_name"] == "document_type"
                and corr["previous_value"] == ""
                and corr["corrected_value"] == "BIM_IFC"
                for corr in str_model["corrections"]
            )
        )
        self.assertIn("haparchida-ifc-json", str_model["revisions"][0]["linked_haparchida_artifacts"])
        self.assertTrue(any(ev["event_type"] == "metadata_corrected" for ev in cde_data["events"]))
        self.assertTrue(any(d["type"] == "status_mismatch_register_vs_plankopf" for d in arc_l1["discrepancies"]))

        # Phase 5 & 6: Executive Markdown, DBL DNA, RAG chunks, MCP backend & SQLite history
        md_text = Path(res["files"]["overview_md"]).read_text(encoding="utf-8")
        fm = yaml.safe_load(md_text.split("---", 2)[1])
        self.assertEqual(fm["project_id"], "PRJ01")
        self.assertEqual(dna["schema"], "cde.project_dna/1")

        mcp_backend = CdeReadOnlyBackend(self.out_dir)
        self.assertEqual(mcp_backend.get_project_manifest()["project_id"], "PRJ01")
        self.assertEqual(len(mcp_backend.query_containers(status="Unknown")), 0)

        hist = read_history_summary(self.out_dir / "_history", container_id="PRJ01-ARC-B1-01-DR-A-0101")
        self.assertGreaterEqual(hist["event_count"], 5)

    def test_determinism_across_wallclock_and_idempotent_ledger(self) -> None:
        out1 = self.tmp_path / "run1"
        out2 = self.tmp_path / "run2"
        self._run_full(out1)
        time.sleep(1.05)  # Regression Bug #5a: ensure wall-clock second ticks between runs
        self._run_full(out2)
        self.assertEqual(
            (out1 / "prj01.cde.json").read_text(encoding="utf-8"),
            (out2 / "prj01.cde.json").read_text(encoding="utf-8"),
        )
        res_again = self._run_full(out1)
        self.assertEqual(res_again["ledger"]["appended_events"], 0)

    def test_anonymize_scrubs_unmapped_fields_and_emails(self) -> None:
        out_anon = self.tmp_path / "anon"
        res = self._run_full(out_anon, anonymize=True)
        raw_text = Path(res["files"]["cde_json"]).read_text(encoding="utf-8")
        self.assertNotIn("pm.beta@example.org", raw_text)
        self.assertNotIn("Studio Alpha", raw_text)
        self.assertNotIn("Client Gamma", raw_text)

    def test_yaml_frontmatter_escaping_with_quotes_and_colons(self) -> None:
        # Regression Bug #8: tricky project name with quotes, colons, and backslashes
        tricky_name = 'Civic "Alpha": Phase 1\\2 — Test'
        out_q = self.tmp_path / "tricky_yaml"
        res = self._run_full(out_q, project_name=tricky_name)
        md_text = Path(res["files"]["overview_md"]).read_text(encoding="utf-8")
        fm = yaml.safe_load(md_text.split("---", 2)[1])
        self.assertEqual(fm["project_name"], tricky_name)

    def test_same_revision_sha256_conflict_flagged(self) -> None:
        # Regression Bug #2b: conflicting SHA-256 on same container_id + revision_id across 2 registers
        reg1 = self.tmp_path / "r1.json"
        reg2 = self.tmp_path / "r2.json"
        reg1.write_text(json.dumps([{"container_id": "PRJ01-ARC-B1-01-DR-A-9999", "revision": "C01", "status": "Published", "sha256": "a" * 64}]), encoding="utf-8")
        reg2.write_text(json.dumps([{"container_id": "PRJ01-ARC-B1-01-DR-A-9999", "revision": "C01", "status": "Published", "sha256": "b" * 64}]), encoding="utf-8")
        out_conf = self.tmp_path / "sha_conflict"
        res = run_pipeline(
            project_id="PRJ_SHA",
            project_name="SHA Conflict Test",
            out_dir=out_conf,
            registers=[(str(reg1), "iso19650_generic"), (str(reg2), "iso19650_generic")],
            generated_at="2026-12-06T12:00:00Z",
        )
        cde = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        self.assertTrue(any(d["type"] == "sha256_mismatch_same_revision" for d in cde["discrepancies"]))

    def test_windows_drive_letter_cli_arg_and_status_boundaries(self) -> None:
        # Regression Bug #7 & Bug #1
        self.assertEqual(parse_register_arg(r"D:\exports\register.csv"), (r"D:\exports\register.csv", "iso19650_generic"))
        self.assertEqual(parse_register_arg(r"D:\exports\register.csv:thinkproject_de"), (r"D:\exports\register.csv", "thinkproject_de"))
        self.assertEqual(normalize_iso19650_status("03_Published")[0], "Published")
        self.assertEqual(normalize_iso19650_status("01_WIP")[0], "WIP")
        self.assertEqual(normalize_iso19650_status("02_Shared_S3"), ("Shared", "S3"))
        self.assertEqual(infer_discipline_from_container_id("PRJ01-FIR-B1-XX-RP-F-0001"), "FIR")

    def test_cli_profiles_and_convert(self) -> None:
        self.assertEqual(cli_main(["profiles"]), 0)
        cli_out = self.tmp_path / "cli_out"
        rc = cli_main(
            [
                "convert",
                "--project-id", "PRJ_CLI",
                "--opencde", str(self.fixtures["opencde_json"]),
                "--out", str(cli_out),
            ]
        )
        self.assertEqual(rc, 0)
        self.assertTrue((cli_out / "00_Project_Overview.md").is_file())


if __name__ == "__main__":
    unittest.main()
