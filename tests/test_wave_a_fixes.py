# SPDX-License-Identifier: Apache-2.0
"""Regression tests for haparchida-cde-json."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from cde_json.adapters.bcf_xml import ingest_bcf_xml
from cde_json.adapters.icdd import ingest_icdd_archive
from cde_json.anonymize import anonymize_spine
from cde_json.controlling import evaluate_delivery_controlling
from cde_json.models import BcfIssueRecord, ContainerRecord, ProjectSpine, RevisionRecord, StakeholderOrg
from cde_json.normalize import infer_discipline_from_container_id, normalize_iso19650_status, normalize_timestamp
from cde_json.pipeline import run_pipeline
from cde_json.reconcile import _is_rejection_outcome


class WaveACdeHardeningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_archived_container_does_not_pass_published_gate(self) -> None:
        spine = ProjectSpine(
            project_id="P1",
            project_name="Gate Test",
            generated_at="2026-12-13T00:00:00Z",
            containers=[
                ContainerRecord(
                    container_id="P1-ARC-B1-01-DR-A-0101",
                    discipline="ARC",
                    current_status="Archived",
                    current_phase="LP5",
                    revisions=[RevisionRecord(revision_id="C01", container_id="P1-ARC-B1-01-DR-A-0101",
                                              cde_source_id="s1", source_adapter="tabular",
                                              status="Archived", phase="LP5")],
                )
            ],
        )
        ctrl = evaluate_delivery_controlling(spine, "hoai_lp1_lp9")
        lp5 = next(g for g in ctrl["gates"] if g["gate_id"] == "LP5_AUSFUEHRUNG")
        arc = next(d for d in lp5["disciplines"] if d["discipline"] == "ARC")
        self.assertNotEqual(arc["state"], "PASS")
        self.assertEqual(arc["ready_containers"], 0)

    def test_partial_discipline_does_not_pass_gate_and_phase_aliases_match(self) -> None:
        spine = ProjectSpine(
            project_id="P1",
            project_name="Partial Gate Test",
            generated_at="2026-12-13T00:00:00Z",
            containers=[
                ContainerRecord(
                    container_id="P1-ARC-B1-01-DR-A-0101",
                    discipline="ARC",
                    current_status="Published",
                    current_phase="LPH 5",
                    revisions=[RevisionRecord(revision_id="C01", container_id="P1-ARC-B1-01-DR-A-0101",
                                              cde_source_id="s1", source_adapter="tabular",
                                              status="Published", phase="LPH 5")],
                ),
                ContainerRecord(
                    container_id="P1-ARC-B1-02-DR-A-0102",
                    discipline="ARC",
                    current_status="WIP",
                    current_phase="LP 5",
                    revisions=[RevisionRecord(revision_id="P01", container_id="P1-ARC-B1-02-DR-A-0102",
                                              cde_source_id="s1", source_adapter="tabular",
                                              status="WIP", phase="LP 5")],
                ),
            ],
        )
        ctrl = evaluate_delivery_controlling(spine, "hoai_lp1_lp9")
        lp5 = next(g for g in ctrl["gates"] if g["gate_id"] == "LP5_AUSFUEHRUNG")
        arc = next(d for d in lp5["disciplines"] if d["discipline"] == "ARC")
        self.assertEqual(arc["matching_containers"], 2)
        self.assertEqual(arc["ready_containers"], 1)
        self.assertEqual(arc["state"], "WARN_PARTIAL")

    def test_natural_semantic_revision_sorting_and_no_false_rejection(self) -> None:
        reg = self.tmp / "revs.csv"
        reg.write_text(
            "container_id,title,filename,revision,status,review_outcome,uploaded_at\n"
            "P1-ARC-B1-01-DR-A-0101,Plan,p.pdf,P02,Shared,Approved - no revision needed,2026-11-01\n"
            "P1-ARC-B1-01-DR-A-0101,Plan,p.pdf,P10,Shared,Approved,2026-11-01\n"
            "P1-ARC-B1-01-DR-A-0101,Plan,p.pdf,C01,Published,Approved,2026-11-01\n",
            encoding="utf-8",
        )
        res = run_pipeline(
            project_id="P1", project_name="Rev Sort", out_dir=self.tmp / "out",
            registers=[(str(reg), "iso19650_generic")], generated_at="2026-12-13T00:00:00Z",
        )
        cde = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        c = cde["containers"][0]
        self.assertEqual([r["revision_id"] for r in c["revisions"]], ["P02", "P10", "C01"])
        self.assertEqual(c["current_revision"], "C01")
        self.assertFalse(any(ev["event_type"] == "rejected" for ev in cde["events"]))

    def test_status_rules_b_codes_folder_names_and_role_collisions(self) -> None:
        self.assertEqual(normalize_iso19650_status("B2"), ("Published", "B2"))
        self.assertEqual(normalize_iso19650_status("A1_Building", from_folder=True)[0], "Unknown")
        self.assertEqual(normalize_iso19650_status("S1_South", from_folder=True)[0], "Unknown")
        self.assertEqual(normalize_iso19650_status("03_Published", from_folder=True)[0], "Published")
        # Ambiguous UK-NA vs DE role codes F and B are not silently misclassified from role alone
        self.assertEqual(infer_discipline_from_container_id("PRJ01-XYZ-B1-XX-RP-F-0001"), "")
        self.assertEqual(infer_discipline_from_container_id("PRJ01-XYZ-B1-XX-RP-B-0001"), "")
        # Naive timestamp flags explicit warning
        _ts, warn = normalize_timestamp("2026-11-01 10:00:00")
        self.assertIsNotNone(warn)
        self.assertIn("naive_timestamp", warn)

    def test_bcf_viewpoint_ignores_visibility_exceptions(self) -> None:
        bcf = self.tmp / "test.bcfzip"
        with zipfile.ZipFile(bcf, "w") as zf:
            zf.writestr("t1/markup.bcf", '<Markup><Topic Guid="t1" TopicStatus="Open"><Title>Clash</Title></Topic></Markup>')
            zf.writestr(
                "t1/viewpoint.bcfv",
                '<VisualizationInfo><Components>'
                '<Selection><Component IfcGuid="GUID_SELECTED"/></Selection>'
                '<Visibility DefaultVisibility="true"><Exceptions><Component IfcGuid="GUID_HIDDEN"/></Exceptions></Visibility>'
                '</Components></VisualizationInfo>',
            )
        _src, issues, _w = ingest_bcf_xml(bcf)
        self.assertEqual(issues[0].affected_ifc_guids, ["GUID_SELECTED"])

    def test_icdd_preserves_directed_link_elements_and_subdir_paths(self) -> None:
        icdd = self.tmp / "pkg.icdd"
        with zipfile.ZipFile(icdd, "w") as zf:
            zf.writestr("Payload documents/a/plan.pdf", b"AAAA")
            zf.writestr("Payload documents/b/plan.pdf", b"BBBB")
            zf.writestr(
                "index.rdf",
                '<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
                'xmlns:ct="https://standards.iso.org/iso/21597/-1/ed-1/en/Container#">'
                '<ct:InternalDocument rdf:about="#docA"><ct:filename>a/plan.pdf</ct:filename></ct:InternalDocument>'
                '<ct:InternalDocument rdf:about="#docB"><ct:filename>b/plan.pdf</ct:filename></ct:InternalDocument>'
                '</rdf:RDF>',
            )
            zf.writestr(
                "Payload triples/links.rdf",
                '<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
                'xmlns:ls="https://standards.iso.org/iso/21597/-1/ed-1/en/Linkset#">'
                '<ls:LinkElement rdf:about="#le1"><ls:hasDocument rdf:resource="#docA"/><ls:identifier>GUID_1</ls:identifier></ls:LinkElement>'
                '<ls:LinkElement rdf:about="#le2"><ls:hasDocument rdf:resource="#docB"/><ls:identifier>ROOM_1</ls:identifier></ls:LinkElement>'
                '<ls:DirectedBinaryLink rdf:about="#lnk1">'
                '<ls:hasToLinkElement rdf:resource="#le2"/>'
                '<ls:hasFromLinkElement rdf:resource="#le1"/>'
                '</ls:DirectedBinaryLink></rdf:RDF>',
            )
        _src, revs, links, _w = ingest_icdd_archive(icdd)
        by_id = {r.container_id: r for r in revs}
        self.assertNotEqual(by_id["docA"].sha256, by_id["docB"].sha256)
        self.assertEqual(len(links), 1)
        self.assertEqual((links[0].source_id, links[0].target_id), ("docA#GUID_1", "docB#ROOM_1"))

    def test_anonymize_two_pass_and_word_boundaries(self) -> None:
        spine = ProjectSpine(
            project_id="P1",
            project_name="Anon",
            generated_at="2026-12-13T00:00:00Z",
            stakeholders=[StakeholderOrg(org_id="ARC", name="Studio B+C GmbH", contacts=["Clara Weber"])],
            containers=[
                ContainerRecord(
                    container_id="DOC-1",
                    revisions=[RevisionRecord(revision_id="P01", container_id="DOC-1", cde_source_id="s1",
                                              source_adapter="tabular", uploaded_by="Max",
                                              review_comments="Maximum load checked by Max, Alice, and Clara Weber at Studio B+C GmbH")],
                )
            ],
            bcf_issues=[BcfIssueRecord(topic_guid="t1", title="Action for Max on facade", creation_author="Alice")],
        )
        anonymize_spine(spine, salt="test-salt")
        comment = spine.containers[0].revisions[0].review_comments
        self.assertIn("Maximum", comment)
        self.assertNotIn("Alice", comment)
        self.assertNotIn("Clara Weber", comment)
        self.assertNotIn("Studio B+C", comment)
        self.assertNotIn(" Max,", comment)
        self.assertNotIn("Max", spine.bcf_issues[0].title)

    def test_date_only_timestamp_no_tz_warning_and_entwurf_and_negated_rejection(self) -> None:
        _iso_date, warn_date = normalize_timestamp("2026-10-01")
        self.assertIsNone(warn_date)
        _iso_dt, warn_dt = normalize_timestamp("2026-10-01 14:30:00")
        self.assertIsNotNone(warn_dt)
        self.assertIn("naive_timestamp_assumed_utc", warn_dt or "")
        st, _suit = normalize_iso19650_status("Entwurf")
        self.assertEqual(st, "Unknown")
        self.assertFalse(_is_rejection_outcome("Comments - no rejection"))
        self.assertTrue(_is_rejection_outcome("Status C - Rejected"))


if __name__ == "__main__":
    unittest.main()
