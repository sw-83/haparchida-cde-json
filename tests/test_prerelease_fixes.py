# SPDX-License-Identifier: Apache-2.0
"""Pre-release regression tests (code audit 2026-12-15): path filter, MIDP 5C, context_stale, project-id slug."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from cde_json.adapters.bcf_xml import ingest_bcf_xml
from cde_json.card_writer import _issue_subjects, _safe_raw, _safe_str
from cde_json.cli import main as cli_main
from cde_json.context import _valid_context_str
from cde_json.contract import card_check
from cde_json.midp import _match_container, evaluate_midp_5c, load_midp_schedule
from cde_json.models import ContainerRecord, ProjectSpine, safe_slug
from cde_json.normalize import stable_id
from cde_json.pipeline import run_pipeline

CID = "PRJ01-ARC-B1-01-DR-A-0101"
NO_SALT_WARNING = "no --anon-salt given: actor hashes omitted"


class PreReleaseFixTests(unittest.TestCase):
    def test_bcf20_components_without_selection_element_are_linked(self) -> None:
        """BCF 2.0 marks components with Selected="true" directly under <Components>; there is no <Selection>."""
        viewpoint = (
            '<VisualizationInfo><Components>'
            '<Component IfcGuid="GUID_SELECTED" Selected="true" Visible="true"/>'
            '<Component IfcGuid="GUID_CONTEXT" Selected="false" Visible="true"/>'
            '<Component IfcGuid="GUID_HIDDEN" Visible="false"/>'
            '</Components></VisualizationInfo>'
        )
        markup = '<Markup><Topic Guid="T1" TopicStatus="Open"><Title>Clash</Title></Topic></Markup>'
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "check.bcfzip"
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("bcf.version", '<Version VersionId="2.0"/>')
                zf.writestr("T1/markup.bcf", markup)
                zf.writestr("T1/viewpoint.bcfv", viewpoint)
            _source, issues, _warnings = ingest_bcf_xml(path)
        self.assertEqual(issues[0].affected_ifc_guids, ["GUID_SELECTED"])

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _register(self, title: str = "First Floor Plan") -> Path:
        reg = self.tmp / "register.csv"
        reg.write_text(
            "Document ID,Title,Revision,Status,Discipline\n"
            f"{CID},{title},C01,Published,ARC\n",
            encoding="utf-8",
        )
        return reg

    # 1. Absolute paths anywhere in a string -------------------------------------------------

    def test_abs_path_inside_text_is_redacted(self) -> None:
        self.assertEqual(_safe_raw("Export of /Users/username/Desktop/plan.pdf"), "Export of plan.pdf")
        self.assertEqual(_safe_raw("see C:\\Users\\username\\x.pdf"), "see x.pdf")
        for leaky in (
            "Export of /Users/username/Desktop/plan.pdf",
            "see C:\\Users\\username\\x.pdf",
            "share \\\\server\\jane\\x.pdf",
            "open file:///home/username/x.pdf",
            "copy in ~/Desktop/x.pdf",
            "mounted (/Volumes/Example/x.pdf)",
        ):
            self.assertFalse(_safe_str(leaky), leaky)
            self.assertFalse(_valid_context_str("title", leaky), leaky)

    def test_urls_and_relative_paths_are_kept(self) -> None:
        for ok in ("see https://example.com/home/page", "data/tmp/a.csv", "Plan A/B"):
            self.assertTrue(_safe_str(ok), ok)
            self.assertEqual(_safe_raw(ok), ok)

    def test_card_has_no_path_from_title(self) -> None:
        reg = self._register("Export of /Users/username/Desktop/plan.pdf")
        res = run_pipeline(
            project_id="PRJ01", project_name="Path Leak", out_dir=self.tmp / "out",
            registers=[(str(reg), "iso19650_generic")], generated_at="2026-11-18T12:00:00Z",
        )
        text = Path(res["files"]["card_json"]).read_text(encoding="utf-8")
        self.assertNotIn("jane.doe", text)
        self.assertNotIn("/Users/", text)
        self.assertEqual(card_check.validate_card(json.loads(text)), [])

    # 2. Malformed / empty MIDP --------------------------------------------------------------

    def test_midp_empty_or_invalid_schedule_raises(self) -> None:
        bad = {
            "only_key.yaml": "Deliverables:\n",
            "empty.yaml": "",
            "broken.yaml": "deliverables: [\n",
            "not_list.yaml": "deliverables: some text\n",
            "header_only.csv": "deliverable_id,container_id\n",
        }
        for name, content in bad.items():
            p = self.tmp / name
            p.write_text(content, encoding="utf-8")
            with self.assertRaises(ValueError, msg=name):
                load_midp_schedule(p)

    def test_midp_zero_total_is_not_100_percent(self) -> None:
        report = evaluate_midp_5c(ProjectSpine(project_id="P1"), [])
        self.assertIsNone(report["summary"]["overall_pass_pct"])
        self.assertTrue(all(v is None for v in report["summary"]["rates_5c_pct"].values()))

    # 3. MIDP matching without container_id -------------------------------------------------

    def test_midp_item_without_criteria_matches_nothing(self) -> None:
        arc = ContainerRecord(container_id=CID, discipline="ARC")
        self.assertIsNone(_match_container({"deliverable_id": "D-X"}, [arc]))

    def test_midp_task_team_maps_to_discipline(self) -> None:
        arc = ContainerRecord(container_id=CID, discipline="ARC")
        self.assertIsNone(_match_container({"deliverable_id": "D-FIRE-01", "task_team": "FIRE"}, [arc]))
        self.assertIs(_match_container({"deliverable_id": "D-ARC-01", "task_team": "arc"}, [arc]), arc)

    # 4. context_stale only for an unknown or changed source --------------------------------

    def _run_with_registry(self, cards: list[dict] | None) -> list[str]:
        reg = self._register()
        registry: dict = {
            "schema": "haparchida.registry/1",
            "producer": {
                "tool": "haparchida-aec-orchestrator", "version": "0.1.0",
                "schema": "haparchida.registry/1", "generated_at": "2026-01-01T00:00:00Z",
            },
            "entities": [{"key": f"container:{CID}", "type": "container", "resolved": {}, "links": []}],
            "open_questions": [],
        }
        if cards is not None:
            registry["cards"] = cards
        reg_file = self.tmp / "registry.json"
        reg_file.write_text(json.dumps(registry), encoding="utf-8")
        res = run_pipeline(
            project_id="PRJ01", project_name="Ctx", out_dir=self.tmp / "out",
            registers=[(str(reg), "iso19650_generic")], context_path=str(reg_file),
            generated_at="2026-11-18T12:00:00Z",  # newer than the registry: must not warn by itself
        )
        card = json.loads(Path(res["files"]["card_json"]).read_text(encoding="utf-8"))
        return [w for w in card["warnings"] if w.startswith("context_stale")]

    def _cde_card_entry(self, sha: str) -> dict:
        return {"converter": "haparchida-cde-json", "card_id": card_check.card_id("haparchida-cde-json", sha),
                "source": {"sha256": sha}, "state": "ok"}

    def test_context_not_stale_when_registry_links_current_source(self) -> None:
        reg = self._register()
        current = card_check.bundle_sha256([card_check.sha256_file(reg)])
        self.assertEqual(self._run_with_registry([self._cde_card_entry(current)]), [])

    def test_context_stale_when_registry_links_other_source(self) -> None:
        warns = self._run_with_registry([self._cde_card_entry("0" * 64)])
        self.assertEqual(len(warns), 1)
        self.assertIn("another CDE source", warns[0])

    def test_context_stale_when_registry_has_no_link(self) -> None:
        warns = self._run_with_registry(None)
        self.assertEqual(len(warns), 1)
        self.assertIn("no link", warns[0])

    # 5. --project-id cannot leave --out ------------------------------------------------------

    def test_safe_slug(self) -> None:
        self.assertEqual(safe_slug("PRJ01"), "prj01")
        self.assertEqual(safe_slug("My Project"), "my_project")
        for raw in ("../escaped", "..\\escaped", "/abs/escaped", "a/../../b"):
            slug = safe_slug(raw)
            self.assertNotIn("/", slug, raw)
            self.assertNotIn("\\", slug, raw)
            self.assertNotIn("..", slug, raw)
        for raw in ("..", "", "/"):
            with self.assertRaises(ValueError, msg=raw):
                safe_slug(raw)

    def test_project_id_traversal_stays_in_out_dir(self) -> None:
        reg = self._register()
        out = self.tmp / "work" / "out"
        res = run_pipeline(
            project_id="../escaped", project_name="Traversal", out_dir=out,
            registers=[(str(reg), "iso19650_generic")], generated_at="2026-11-18T12:00:00Z",
        )
        self.assertEqual(sorted(p.name for p in (self.tmp / "work").iterdir()), ["out"])
        for key in ("cde_json", "card_json"):
            self.assertEqual(Path(res["files"][key]).resolve().parent, out.resolve(), key)

    # 6. Name hashes only with the user's own --anon-salt --------------------------------------

    def _run_with_actors(self, anon_salt: str | None, anonymize: bool = False) -> tuple[dict, dict]:
        """Convert one register with an uploader and an approver; return (card, claims of the revision by key)."""
        reg = self.tmp / "actors.csv"
        reg.write_text(
            "Document ID,Title,Revision,Status,Uploaded By,Approved By\n"
            f"{CID},First Floor Plan,C01,Published,Alice Example,Bob Example\n",
            encoding="utf-8",
        )
        res = run_pipeline(
            project_id="PRJ01", project_name="Salt", out_dir=self.tmp / "out",
            registers=[(str(reg), "iso19650_generic")], generated_at="2026-11-18T12:00:00Z",
            anonymize=anonymize, anon_salt=anon_salt,
        )
        card = json.loads(Path(res["files"]["card_json"]).read_text(encoding="utf-8"))
        self.assertEqual(card_check.validate_card(card), [])
        rev = next(s for s in card["subjects"] if s["type"] == "revision")
        return card, {c["key"]: c["value"] for c in rev["claims"]}

    def test_no_anon_salt_writes_role_only_and_warns_once(self) -> None:
        for salt in (None, "", "  "):
            with self.subTest(salt=salt):
                card, claims = self._run_with_actors(salt)
                self.assertNotIn("actor_hash", json.dumps(card["subjects"]))
                self.assertEqual(claims["provenance.contractual_role"], "appointing_party")
                self.assertEqual(card["warnings"].count(NO_SALT_WARNING), 1)

    def test_own_anon_salt_writes_actor_hash(self) -> None:
        card, claims = self._run_with_actors("my-own-key")
        expected = card_check.pseudonymize_actor("Bob Example", contractual_role="appointing_party", salt="my-own-key")
        self.assertEqual(claims["provenance.actor_hash"], expected)
        self.assertNotIn(NO_SALT_WARNING, card["warnings"])

    def test_bcf_issue_actor_hash_needs_salt(self) -> None:
        issues = [{"topic_guid": "t1", "assigned_to": "Alice Example"}]
        for salt, has_hash in (("", False), ("my-own-key", True)):
            subjects, _rels = _issue_subjects(issues, set(), provenance_salt=salt)
            keys = {c["key"] for c in subjects[0]["claims"]}
            self.assertIn("issue.assigned_role", keys)
            self.assertEqual("provenance.actor_hash" in keys, has_hash, salt)

    def test_anonymize_without_salt_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, "--anon-salt"):
            self._run_with_actors(None, anonymize=True)
        self.assertFalse((self.tmp / "out").exists(), "nothing may be written before the refusal")

    def test_anonymized_outputs_hold_no_name_and_no_plain_hash_of_it(self) -> None:
        self._run_with_actors("my-own-key", anonymize=True)
        files = [p for p in (self.tmp / "out").rglob("*") if p.is_file()]
        self.assertTrue(files)
        for name in ("Alice Example", "Bob Example"):
            for needle in (name, stable_id("ORG", name)):
                for p in files:
                    self.assertNotIn(needle.encode(), p.read_bytes(), p.name)

    # 7. Clean CLI errors ---------------------------------------------------------------------

    def _assert_cli_error(self, *extra: str) -> str:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = cli_main(["convert", "--register", str(self._register()), "--out", str(self.tmp / "out"), *extra])
        self.assertEqual(rc, 2)
        lines = err.getvalue().splitlines()
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("error: "), lines[0])
        self.assertFalse((self.tmp / "out").exists(), "bad input must not leave half an output folder")
        return lines[0]

    def test_cli_missing_inputs_are_one_error_line(self) -> None:
        self.assertIn("folder not found", self._assert_cli_error("--folder", str(self.tmp / "nope")))
        self._assert_cli_error("--context", str(self.tmp / "nope.json"))
        self._assert_cli_error("--midp", str(self.tmp / "nope.yaml"))
        self.assertIn("folder not found", self._assert_cli_error("--link-workspace", str(self.tmp / "nope")))

    def test_cli_bad_project_id_is_one_error_line(self) -> None:
        self.assertIn("--project-id", self._assert_cli_error("--project-id", ".."))

    def test_cli_malformed_midp_is_one_error_line(self) -> None:
        midp = self.tmp / "broken.yaml"
        midp.write_text("deliverables: [\n", encoding="utf-8")
        self.assertIn("broken.yaml", self._assert_cli_error("--midp", str(midp)))


if __name__ == "__main__":
    unittest.main()
