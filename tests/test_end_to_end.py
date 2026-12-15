# SPDX-License-Identifier: Apache-2.0
"""End-to-end and regression test suite for haparchida-cde-json."""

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
            anon_salt="test-salt" if anonymize else None,
            generated_at="2026-12-06T12:00:00Z",
        )

    def test_full_pipeline_reconciliation_federation_and_outputs(self) -> None:
        res = self._run_full(self.out_dir)
        cde_data = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        manifest = json.loads(Path(res["files"]["manifest"]).read_text(encoding="utf-8"))
        dna = json.loads(Path(res["files"]["dna_json"]).read_text(encoding="utf-8"))
        jsonld = json.loads(Path(res["files"]["jsonld_icdd"]).read_text(encoding="utf-8"))

        # Zero-drop column conservation + no leaked mapped keys in openCDE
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

        # Multi-CDE handover reconciliation via SHA-256 (SITE-ARC-0101 -> PRJ01-ARC-B1-01-DR-A-0101)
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

        # Valid URL-encoded JSON-LD IRIs (no raw '$' or spaces in @id)
        self.assertIn("@context", jsonld)
        for node in jsonld["@graph"]:
            for elem in node.get("ls:hasLinkElement", []):
                iri = elem["ls:hasDocument"]["@id"]
                self.assertNotIn(" ", iri)
                self.assertNotIn("$", iri)

        # Sibling metadata correction + revision-level artifact links + event logged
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

        # Executive Markdown, DBL DNA, RAG chunks, MCP backend & SQLite history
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

    def test_malformed_icdd_index_is_a_warning_not_a_crash(self) -> None:
        # An unescaped "&" in index.rdf (e.g. a file name "Fridge-O&M.pdf") must not stop the other sources.
        import zipfile

        broken = self.tmp_path / "broken.icdd"
        with zipfile.ZipFile(broken, "w") as zf:
            zf.writestr("index.rdf", '<?xml version="1.0"?>\n<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                                     "<ct:name>Fridge-O&M.pdf</ct:name></rdf:RDF>")
        result = run_pipeline(
            project_id="PRJ01",
            project_name="Broken ICDD",
            out_dir=self.tmp_path / "icdd_broken_out",
            registers=[(str(self.fixtures["thinkproject_csv"]), "thinkproject_de")],
            icdd_files=[str(broken)],
        )
        spine = json.loads((self.tmp_path / "icdd_broken_out" / "prj01.cde.json").read_text(encoding="utf-8"))
        self.assertTrue(any("index.rdf:xml_parse_error" in w for w in spine["warnings"]))
        self.assertTrue(spine["containers"], "register containers must still be written")
        self.assertIsInstance(result, dict)

    def _register(self, name: str, rows: list[str]) -> str:
        p = self.tmp_path / name
        p.write_text("container_id,title,filename,revision,status,sha256,uploaded_at\n" + "\n".join(rows) + "\n", encoding="utf-8")
        return str(p)

    def test_same_file_twice_in_one_register_stays_two_containers(self) -> None:
        sha = "a" * 64
        reg = self._register("one.csv", [f"DOC-A,Cabinet A,Shared.pdf,C01,Published,{sha},2026-11-01",
                                         f"DOC-B,Cabinet B,Shared.pdf,C01,Published,{sha},2026-11-01"])
        run_pipeline(project_id="PRJ01", project_name="Same file", out_dir=self.tmp_path / "o1",
                     registers=[(reg, "iso19650_generic")])
        spine = json.loads((self.tmp_path / "o1" / "prj01.cde.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(c["container_id"] for c in spine["containers"]), ["DOC-A", "DOC-B"])

    def test_same_file_across_handovers_still_merges(self) -> None:
        sha = "b" * 64
        old = self._register("old.csv", [f"OLD-1,Plan,Plan.pdf,P01,Shared,{sha},2026-09-01"])
        new = self._register("new.csv", [f"NEW-1,Plan,Plan.pdf,P01,Shared,{sha},2026-10-01"])
        run_pipeline(project_id="PRJ01", project_name="Handover", out_dir=self.tmp_path / "o2",
                     registers=[(old, "iso19650_generic"), (new, "iso19650_generic")])
        spine = json.loads((self.tmp_path / "o2" / "prj01.cde.json").read_text(encoding="utf-8"))
        self.assertEqual(len(spine["containers"]), 1)
        self.assertEqual(spine["containers"][0]["migrated_from_ids"], ["NEW-1"])

    def test_bcf21_document_reference_resolves_to_container_by_file_name(self) -> None:
        import zipfile

        reg = self._register("reg.csv", ["PRJ01-ARC-B1-01-DR-A-0101,Plan,PRJ01-ARC-B1-01-DR-A-0101_P02.pdf,P02,Shared,,2026-11-02"])
        bcf = self.tmp_path / "issues.bcfzip"
        with zipfile.ZipFile(bcf, "w") as zf:
            zf.writestr("bcf.version", '<Version VersionId="2.1"/>')
            zf.writestr("t1/markup.bcf",
                        '<Markup><Topic Guid="t1" TopicStatus="Open"><Title>Area check</Title>'
                        '<DocumentReference Guid="ref-guid-1" isExternal="true">'
                        "<ReferencedDocument>sheets/prj01-arc-b1-01-dr-a-0101_p02.PDF</ReferencedDocument>"
                        "</DocumentReference></Topic></Markup>")
        run_pipeline(project_id="PRJ01", project_name="BCF", out_dir=self.tmp_path / "o3",
                     registers=[(reg, "iso19650_generic")], bcf_files=[str(bcf)])
        spine = json.loads((self.tmp_path / "o3" / "prj01.cde.json").read_text(encoding="utf-8"))
        self.assertEqual(spine["bcf_issues"][0]["linked_container_ids"], ["PRJ01-ARC-B1-01-DR-A-0101"])
        rev = spine["containers"][0]["revisions"][0]
        self.assertIn("t1", rev["linked_bcf_ids"])

    def test_same_revision_chain_from_two_sources_has_unique_events_and_links(self) -> None:
        rows = ["PRJ01-ARC-B1-01-DR-A-0101,Plan,Plan_P01.pdf,P01,Shared,,2026-10-01",
                "PRJ01-ARC-B1-01-DR-A-0101,Plan,Plan_P02.pdf,P02,Published,,2026-11-02"]
        a = self._register("cde_a.csv", rows)
        # the second source sees the same files later (like a folder copy made after the register export)
        b = self._register("cde_b.csv", [r.replace("2026-10-01", "2026-12-01").replace("2026-11-02", "2026-12-02") for r in rows])
        run_pipeline(project_id="PRJ01", project_name="Two sources", out_dir=self.tmp_path / "o5",
                     registers=[(a, "iso19650_generic"), (b, "iso19650_generic")])
        data = json.loads((self.tmp_path / "o5" / "prj01.cde.json").read_text(encoding="utf-8"))
        event_ids = [e["event_id"] for e in data["events"]]
        self.assertEqual(len(event_ids), len(set(event_ids)), "event ids must be unique")
        self.assertEqual(sum(1 for e in data["events"] if e["event_type"] == "status_changed"), 3,
                         "each source keeps its own status changes")
        p02_to_p01 = [l for l in data["semantic_links"] if l["relation"] == "SUPERSEDES"
                      and l["source_id"].endswith("@P02") and l["target_id"].endswith("@P01")]
        self.assertEqual(len(p02_to_p01), 1)
        backward = [l for l in data["semantic_links"] if l["relation"] == "SUPERSEDES"
                    and l["source_id"].endswith("@P01")]
        self.assertEqual(backward, [], "an older revision re-reported later must not supersede a newer one")

    def test_same_topic_from_bcf_and_opencde_counts_once(self) -> None:
        import zipfile

        reg = self._register("reg_dup.csv", ["PRJ01-ARC-B1-01-DR-A-0101,Plan,Plan.pdf,P01,Shared,,2026-11-02"])
        bcf = self.tmp_path / "dup.bcfzip"
        with zipfile.ZipFile(bcf, "w") as zf:
            zf.writestr("bcf.version", '<Version VersionId="2.1"/>')
            zf.writestr("t9/markup.bcf",
                        '<Markup><Topic Guid="t9" TopicStatus="Open"><Title>Door width</Title>'
                        '<DocumentReference Guid="r9" isExternal="true">'
                        "<ReferencedDocument>Plan.pdf</ReferencedDocument>"
                        "</DocumentReference></Topic></Markup>")
        snap = self.tmp_path / "snap_dup.json"
        snap.write_text(json.dumps({"documents": [], "bcf_topics": [
            {"guid": "t9", "title": "Door width", "topic_status": "Open",
             "linked_container_ids": ["PRJ01-ARC-B1-01-DR-A-0101"]}]}), encoding="utf-8")
        result = run_pipeline(project_id="PRJ01", project_name="Dup topic", out_dir=self.tmp_path / "o4",
                     registers=[(reg, "iso19650_generic")], bcf_files=[str(bcf)], opencde_files=[str(snap)])
        data = json.loads((self.tmp_path / "o4" / "prj01.cde.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["bcf_issues"]), 2, "one issue record per source is kept")
        event_ids = [e["event_id"] for e in data["events"]]
        self.assertEqual(len(event_ids), len(set(event_ids)), "event ids must be unique")
        links = [(l["source_id"], l["target_id"], l["relation"]) for l in data["semantic_links"]]
        self.assertEqual(len(links), len(set(links)), "semantic links must be unique")
        self.assertEqual(result["kpis"]["open_bcf_issues"], 1)
        self.assertEqual(result["kpis"]["total_bcf_issues"], 1)

        # Each record stays separate and names its source (user decision 2026-12-13)
        out = self.tmp_path / "o4"
        sources = sorted({b["cde_source_id"] for b in data["bcf_issues"]})
        self.assertEqual(len(sources), 2)
        chunks = [json.loads(line) for line in (out / "prj01.chunks.jsonl").read_text(encoding="utf-8").splitlines()]
        bcf_chunks = [c for c in chunks if c["chunk_type"] == "bcf_issue"]
        self.assertEqual(sorted(c["chunk_id"] for c in bcf_chunks), [f"PRJ01:bcf:{s}:t9" for s in sources])
        for c in bcf_chunks:
            self.assertIn(f"from source {c['cde_source_id']}", c["text"])
        all_ids = [c["chunk_id"] for c in chunks]
        self.assertEqual(len(all_ids), len(set(all_ids)), "chunk ids must be unique")
        import csv
        with (out / "_library" / "nodes.csv").open(encoding="utf-8") as fh:
            issue_nodes = sorted(r["node_id"] for r in csv.DictReader(fh) if r["node_type"] == "BcfIssue")
        self.assertEqual(issue_nodes, [f"{s}:t9" for s in sources])
        with (out / "_library" / "edges.csv").open(encoding="utf-8") as fh:
            edges = list(csv.DictReader(fh))
        same = [(e["source"], e["target"]) for e in edges if e["relation"] == "SAME_TOPIC"]
        self.assertEqual(same, [(f"{sources[0]}:t9", f"{sources[1]}:t9")])
        tracks = sorted(e["source"] for e in edges if e["relation"] == "TRACKS_ISSUE")
        self.assertEqual(tracks, [f"{s}:t9" for s in sources], "each record links to its container")
        overview = (out / "00_Project_Overview.md").read_text(encoding="utf-8")
        self.assertIn("## BCF Issues by Source", overview)
        for s_id in sources:
            self.assertIn(f"| `{s_id}` |", overview)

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
