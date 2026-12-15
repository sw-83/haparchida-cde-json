# SPDX-License-Identifier: Apache-2.0
"""--link-workspace against the output shapes of the published sibling converters.

The sibling files below are trimmed copies of what ifc-json 0.2.0, vectorpdf-json 0.1.0, pdf-markdown 0.9.0 and
outlook-markdown 0.9.1 write (synthetic values, no real project data). The workspace also holds the catalog.jsonl
files that cde-json and vectorpdf-json write themselves; they must not be read as pdf-markdown output.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cde_json import federate
from cde_json.pipeline import run_pipeline

SHA_B = "b" * 64
SHA_DETAIL = "d" * 64
SHA_MODEL = "e" * 64
SHA_REPORT = "f" * 64


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        path.write_text(data, encoding="utf-8")
    else:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _drawing(sha: str, filename: str, plan: str, revision: str, status: str) -> dict:
    return {
        "schema": "vectorpdf.drawing/1",
        "doc_id": sha[:12],
        "sha256": sha,
        "source_filename": filename,
        "logical_plan_candidate": plan,
        "pages": [{"page_number": 1, "plankopf": {"fields": {"plan_id": plan, "revision": revision, "status": status}}}],
    }


class FederationRealOutputsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.ws = root / "ws"
        self.register = root / "register.csv"
        self.register.write_text(
            "container_id,title,filename,revision,status,suitability,discipline,document_type,phase,level,sha256,uploaded_at\n"
            f"PRJ01-ARC-B1-01-GR-0101,Floor Plan Level 01,PRJ01-ARC-B1-01-GR-0101_RevB.pdf,B,Shared,S3,ARC,Drawing,LP5,01,{SHA_B},2026-10-29\n"
            "PRJ01-ARC-B1-01-GR-0101,Floor Plan Level 01,PRJ01-ARC-B1-01-GR-0101_RevC.pdf,C,Published,A1,ARC,Drawing,LP5,01,,2026-11-18\n"
            f"PRJ01-ARC-B1-01-DT-0404,Facade Detail,PRJ01-ARC-B1-01-DT-0404_RevA.pdf,A,WIP,S0,ARC,Drawing,LP5,,{SHA_DETAIL},2026-11-20\n"
            f"PRJ01-ARC-B1-XX-M3-A-0001,Architecture Model,model.ifc,C01,Published,A1,ARC,,LP5,XX,{SHA_MODEL},2026-11-25\n"
            f"PRJ01-FIR-B1-XX-RP-F-0001,Fire Safety Concept,PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf,C01,Published,A1,,,LP4,XX,{SHA_REPORT},2026-03-05\n",
            encoding="utf-8",
        )
        vp = self.ws / "vectorpdf_out"
        _write(vp / "PRJ01-ARC-B1-01-GR-0101_RevB.json",
               _drawing(SHA_B, "PRJ01-ARC-B1-01-GR-0101_RevB.pdf", "PRJ01-ARC-B1-01-GR-0101", "B", "Shared S3"))
        # Rev C has no hash in the register: it must match by plan ID and file name, and its title block disagrees
        _write(vp / "PRJ01-ARC-B1-01-GR-0101_RevC.json",
               _drawing("c" * 64, "PRJ01-ARC-B1-01-GR-0101_RevC.pdf", "PRJ01-ARC-B1-01-GR-0101", "C", "Shared S3"))
        _write(vp / "PRJ01-ARC-B1-01-DT-0404_RevA.json",
               _drawing(SHA_DETAIL, "PRJ01-ARC-B1-01-DT-0404_RevA.pdf", "PRJ01-ARC-B1-01-DT-0404", "A", "WIP S0"))
        # vectorpdf-json's own cross-sheet catalog (must be ignored)
        _write(vp / "_library" / "catalog.jsonl",
               json.dumps({"doc_id": SHA_B[:12], "sha256": SHA_B, "source_filename": "PRJ01-ARC-B1-01-GR-0101_RevB.pdf"}) + "\n")
        # an earlier cde-json run in the same workspace (must be ignored)
        _write(self.ws / "cde_out" / "_library" / "catalog.jsonl",
               json.dumps({"container_id": "PRJ01-ARC-B1-01-GR-0101", "cde_sources": ["cde_register"], "sha256": SHA_B}) + "\n")
        _write(self.ws / "ifc_out" / "00_manifest.json", {
            "format": "haparchida-ifc-manifest",
            "format_version": "0.2.0",
            "source": {"filename": "model.ifc", "size_bytes": 3729, "sha256": SHA_MODEL, "schema": "IFC4"},
            "vocabulary": {"ifc_class_counts": {"IfcWall": 4, "IfcSpace": 2}},
        })
        _write(self.ws / "pdf_markdown_out" / "_library" / "catalog.jsonl", json.dumps({
            "slug": "prj01-fir-b1-xx-rp-f-0001-c01",
            "doc_id": SHA_REPORT[:12],
            "title": "Fire Safety Concept",
            "source": "docs/PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf",
            "sha256": SHA_REPORT,
            "note": "prj01-fir-b1-xx-rp-f-0001-c01/prj01-fir-b1-xx-rp-f-0001-c01.md",
            "record": "prj01-fir-b1-xx-rp-f-0001-c01/prj01-fir-b1-xx-rp-f-0001-c01.json",
        }) + "\n")
        _write(self.ws / "mail" / "20260301_090000_Fire safety concept C01_1a2b3c4d.md",
               '---\nsubject: "Fire safety concept C01"\nthread: "[[Fire safety concept]]"\n'
               'attachments: ["PRJ01-FIR-B1-XX-RP-F-0001_C01.pdf (120 KB)"]\ntags: ["outlook", "work"]\n---\n\nAttached.\n')

        res = run_pipeline(
            project_id="PRJ01", project_name="Federation", out_dir=root / "out",
            registers=[(str(self.register), "iso19650_generic")], link_workspace=str(self.ws),
            generated_at="2026-12-10T00:00:00Z",
        )
        self.spine = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        self.by_id = {c["container_id"]: c for c in self.spine["containers"]}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def links(self, cid: str) -> dict:
        return self.by_id[cid]["linked_haparchida_artifacts"]

    def test_each_sibling_links_to_the_right_container(self) -> None:
        self.assertEqual(set(self.links("PRJ01-ARC-B1-01-GR-0101")), {"haparchida-vectorpdf-json"})
        self.assertEqual(len(self.links("PRJ01-ARC-B1-01-GR-0101")["haparchida-vectorpdf-json"]), 2)
        self.assertEqual(set(self.links("PRJ01-ARC-B1-01-DT-0404")), {"haparchida-vectorpdf-json"})
        self.assertEqual(set(self.links("PRJ01-ARC-B1-XX-M3-A-0001")), {"haparchida-ifc-json"})
        self.assertEqual(set(self.links("PRJ01-FIR-B1-XX-RP-F-0001")),
                         {"haparchida-pdf-markdown", "haparchida-outlook-markdown"})

    def test_other_catalogs_are_not_read_as_pdf_markdown(self) -> None:
        refs = [r for c in self.by_id.values() for r in c["linked_haparchida_artifacts"].get("haparchida-pdf-markdown", [])]
        self.assertEqual(refs, ["pdf_markdown_out/_library/catalog.jsonl#prj01-fir-b1-xx-rp-f-0001-c01"])

    def test_status_conflict_is_judged_per_revision(self) -> None:
        flags = [d for d in self.spine["discrepancies"] if d["type"] == "status_mismatch_register_vs_plankopf"]
        self.assertEqual(len(flags), 1, flags)
        self.assertIn("revision C", flags[0]["cde_value"])
        self.assertTrue(flags[0]["other_source"].endswith("PRJ01-ARC-B1-01-GR-0101_RevC.json"))

    def test_ifc_manifest_backfills_the_model_type(self) -> None:
        model = self.by_id["PRJ01-ARC-B1-XX-M3-A-0001"]
        self.assertEqual(model["document_type"], "BIM_IFC")
        self.assertTrue(any(c["source_converter"] == "haparchida-ifc-json" for c in model["corrections"]))


def _note(subject: str, attachments: list[str]) -> str:
    return ("---\n" f"subject: {json.dumps(subject)}\n" 'thread: "[[Thread]]"\n'
            f"attachments: {json.dumps(attachments)}\n" 'tags: ["outlook", "work"]\n---\n\nText.\n')


class OutlookNoteMatchingTest(unittest.TestCase):
    """E-mail notes as outlook-markdown 0.9.1 writes them, with the edge cases of real mail."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        ws = root / "ws" / "mail"
        register = root / "register.csv"
        register.write_text(
            "container_id,title,filename,revision,status\n"
            "PRJ01-ARC-B1-01-GR-0101,Floor Plan,PRJ01-ARC-B1-01-GR-0101_RevB.pdf,B,Shared\n"
            "PRJ01-ARC-B1-01-GR-01010,Floor Plan Annex,Annex.pdf,A,WIP\n"
            "PRJ01-STR-B1-XX-RP-S-0002,Structural Report,Statik (1).pdf,C01,Published\n",
            encoding="utf-8",
        )
        # no attachments, container ID in the subject (lower case)
        _write(ws / "a.md", _note("re: comments on prj01-arc-b1-01-gr-0101", []))
        # a file name with brackets, as Windows names copies
        _write(ws / "b.md", _note("Structural report", ["Statik (1).pdf (1,5 MB)"]))
        # three attachments that match nothing, one ID in the subject: one link, not three
        _write(ws / "c.md", _note("PRJ01-ARC-B1-01-GR-0101 markups", ["x1.pdf (1 KB)", "x2.pdf (2 KB)", "x3.pdf (3 KB)"]))
        # `---` inside the subject must not end the front matter
        _write(ws / "d.md", _note("Statik --- please check", ["Statik (1).pdf (1,5 MB)"]))
        # the longer ID must not also link the shorter one that it contains
        _write(ws / "e.md", _note("Annex PRJ01-ARC-B1-01-GR-01010", []))
        res = run_pipeline(
            project_id="PRJ01", project_name="Mail", out_dir=root / "out",
            registers=[(str(register), "iso19650_generic")], link_workspace=str(root / "ws"),
            generated_at="2026-12-10T00:00:00Z",
        )
        spine = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        self.links = [(l["source_id"], l["target_id"]) for l in spine["semantic_links"]
                      if l["provenance"] == "haparchida-outlook-markdown"]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def targets(self, note: str) -> list[str]:
        return sorted(src for src, tgt in self.links if tgt == f"mail/{note}")

    def test_subject_links_a_note_without_attachments(self) -> None:
        self.assertEqual(self.targets("a.md"), ["PRJ01-ARC-B1-01-GR-0101"])

    def test_brackets_in_an_attachment_name_are_kept(self) -> None:
        self.assertEqual(self.targets("b.md"), ["PRJ01-STR-B1-XX-RP-S-0002"])

    def test_one_link_per_note_and_container(self) -> None:
        self.assertEqual(self.targets("c.md"), ["PRJ01-ARC-B1-01-GR-0101"])

    def test_dashes_in_a_value_do_not_end_the_front_matter(self) -> None:
        self.assertEqual(self.targets("d.md"), ["PRJ01-STR-B1-XX-RP-S-0002"])

    def test_longer_id_wins_over_the_shorter_one_inside_it(self) -> None:
        self.assertEqual(self.targets("e.md"), ["PRJ01-ARC-B1-01-GR-01010"])

    def test_helpers(self) -> None:
        self.assertEqual(federate._attachment_file_name("Plan (rev B) (1).pdf (245 KB)"), "Plan (rev B) (1).pdf")
        self.assertEqual(federate._attachment_file_name("Minutes.pdf"), "Minutes.pdf")


class LargeJsonTest(unittest.TestCase):
    def test_large_files_are_parsed_only_when_their_head_names_a_known_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            big_other = Path(tmp) / "model.ifcjson.strict.json"
            big_manifest = Path(tmp) / "00_manifest.json"
            _write(big_other, {"type": "ifcJSON", "data": ["x" * 50] * 100})
            _write(big_manifest, {"format": "haparchida-ifc-manifest", "pad": ["x" * 50] * 100})
            original = federate._JSON_FULL_PARSE_MAX_BYTES
            federate._JSON_FULL_PARSE_MAX_BYTES = 1000
            try:
                self.assertIsNone(federate._load_candidate_json(big_other))
                self.assertEqual(federate._load_candidate_json(big_manifest)["format"], "haparchida-ifc-manifest")
            finally:
                federate._JSON_FULL_PARSE_MAX_BYTES = original


if __name__ == "__main__":
    unittest.main()
