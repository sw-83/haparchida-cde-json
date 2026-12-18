# SPDX-License-Identifier: Apache-2.0
"""Regression tests for wrong values that reached the card, and for names left by --anonymize."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
import zipfile

from cde_json.adapters.opencde_api import fetch_opencde_readonly
from cde_json.normalize import normalize_container_id, normalize_iso19650_status, normalize_timestamp, revision_from_filename, usable_hash
from cde_json.pipeline import run_pipeline
from cde_json.reconcile import _is_approval_outcome, _is_rejection_outcome

CID = "PRJ-ARC-ZZ-01-DR-A-0001"
GENERIC = "iso19650_generic"


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def register(self, text: str, name: str = "register.csv", profile: str = GENERIC) -> tuple[str, str]:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return str(path), profile

    def file(self, rel: str, text: str = "", mtime: int = 0) -> Path:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text or rel, encoding="utf-8")
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def run_all(self, out: str = "out", **kw) -> tuple[dict, dict]:
        """(containers by ID, card) of one run."""
        self.res = res = run_pipeline(project_id="P", project_name="n", out_dir=self.tmp / out, **kw)
        self.data = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
        return {c["container_id"]: c for c in self.data["containers"]}, json.loads(Path(res["files"]["card_json"]).read_text(encoding="utf-8"))


class Status(Case):
    def test_negated_status_is_not_the_status(self) -> None:
        for text, state in (("Not approved", "Unknown"), ("Nicht freigegeben", "Unknown"), ("noch nicht veröffentlicht", "Unknown"),
                            ("Unpublished", "Unknown"), ("To be published", "Unknown"), ("Final draft", "WIP"),
                            ("Not approved, in review", "Shared"), ("Approved", "Published"), ("Freigegeben", "Published"),
                            ("Final", "Published"), ("Shared, not published", "Shared"), ("Approved - not published", "Unknown"),
                            ("Approved (not final)", "Unknown"), ("Published, not yet archived", "Published"),
                            ("Final review - approved", "Published"), ("Unpublished, A1", "Unknown")):
            self.assertEqual(normalize_iso19650_status(text)[0], state, text)
        self.assertEqual(normalize_iso19650_status("04_Not_Published", from_folder=True)[0], "Unknown")
        self.assertEqual(normalize_iso19650_status("Nicht freigegeben", "A1"), ("Unknown", "A1"))

    def test_review_outcomes(self) -> None:
        for text in ("Approved", "No comments - approved", "Zur Ausführung freigegeben", "Freigabe erteilt", "Approved with comments"):
            self.assertTrue(_is_approval_outcome(text), text)
        for text in ("Awaiting approval", "For approval", "Not approved", "Nicht freigegeben", "approval pending", "Zur Freigabe"):
            self.assertFalse(_is_approval_outcome(text), text)
        self.assertTrue(_is_rejection_outcome("Nicht freigegeben"))

    def test_icdd_description_is_not_a_status(self) -> None:
        path = self.tmp / "a.icdd"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("index.rdf", '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:ct="urn:ct#">'
                        '<ct:InternalDocument rdf:about="urn:x#D1"><ct:filename>a.pdf</ct:filename>'
                        "<ct:description>Comments on the approved fire concept</ct:description></ct:InternalDocument></rdf:RDF>")
        found, _ = self.run_all(icdd_files=[str(path)])
        self.assertEqual(found["D1"]["current_status"], "Unknown")
        self.assertIn("fire concept", found["D1"]["unmapped_vendor_fields"]["description"])


class CurrentRevision(Case):
    def test_values_come_from_one_revision(self) -> None:
        found, _ = self.run_all(registers=[self.register(
            f"ID,Rev,Status,Suitability,SHA256,Date\n{CID},C01,Published,A1,{'a' * 64},2024-01-01\n{CID},C02,Rejected,,,2024-02-01\n")])
        c = found[CID]
        self.assertEqual((c["current_revision"], c["current_status"], c["current_suitability"], c["current_sha256"]), ("C02", "Unknown", "", ""))

    def test_undated_newer_revision_is_current(self) -> None:
        found, _ = self.run_all(registers=[self.register(f"ID,Rev,Status,Date\n{CID},P01,Shared,2024-01-01\n{CID},C01,Published,\n")])
        self.assertEqual((found[CID]["current_revision"], found[CID]["current_status"]), ("C01", "Published"))

    def test_file_time_does_not_make_an_archived_file_current(self) -> None:
        self.file(f"p/03_Published/{CID}_C01.pdf", mtime=1700000000)
        self.file(f"p/04_Archived/{CID}_P01.pdf", mtime=1710000000)
        found, card = self.run_all(folders=[str(self.tmp / "p")])
        self.assertEqual((found[CID]["current_revision"], found[CID]["current_status"]), ("C01", "Published"))
        self.assertNotIn("uploaded_at", {c["key"] for s in card["subjects"] for c in s["claims"]})

    def test_register_dates_still_decide(self) -> None:
        self.file(f"p/{CID}_P01.pdf", mtime=1900000000)
        found, _ = self.run_all(registers=[self.register(f"ID,Rev,Status,Date\n{CID},P01,Shared,2024-01-01\n{CID},P02,Shared,2024-02-01\n")],
                                folders=[str(self.tmp / "p")])
        self.assertEqual([r["revision_id"] for r in found[CID]["revisions"]], ["P01", "P01", "P02"])

    def test_status_read_from_the_label_never_beats_a_stated_one(self) -> None:
        self.file(f"p/plans/{CID}_P02.pdf")
        found, _ = self.run_all(registers=[self.register(f"ID,Rev,Status,Date\n{CID},P02,WIP,2024-01-01\n")], folders=[str(self.tmp / "p")])
        self.assertEqual(found[CID]["current_status"], "WIP")


class FolderScan(Case):
    def test_words_are_not_revisions(self) -> None:
        for name, rev, cid in (("Haus_Vorderansicht.pdf", "", "Haus_Vorderansicht"), ("Haus_Versorgung.dwg", "", "Haus_Versorgung"),
                               ("X_Revit.rvt", "", "X_Revit"), ("Plan_P01.pdf", "P01", "Plan"), ("Plan_RevB.pdf", "B", "Plan"),
                               ("Plan_Index_c.pdf", "c", "Plan"), ("Plan_V2.1.pdf", "2.1", "Plan")):
            self.assertEqual((revision_from_filename(name), normalize_container_id(None, name)), (rev, cid), name)

    def test_hidden_folders_and_own_output_are_left_out(self) -> None:
        self.file("p/a.pdf")
        self.file("p/.git/config")
        for _ in range(2):
            found, _card = self.run_all(out="p/_output", folders=[str(self.tmp / "p")])
            self.assertEqual(list(found), ["a"])
        found, _card = self.run_all(out="other", folders=[str(self.tmp / "p")])
        self.assertEqual(list(found), ["a"])

    def test_missing_revision_is_marked_and_takes_a_known_one(self) -> None:
        path = self.file(f"p/plans/{CID}.pdf")
        found, card = self.run_all(folders=[str(self.tmp / "p")])
        self.assertEqual(found[CID]["current_status"], "Unknown")
        claims = [c for s in card["subjects"] for c in s["claims"] if c["key"] == "revision"]
        self.assertTrue(claims)
        self.assertEqual({(c["confidence"], c["origin"]) for c in claims}, {("low", "derived")})
        import hashlib
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        found, _ = self.run_all(out="o2", folders=[str(self.tmp / "p")],
                                registers=[self.register(f"ID,Rev,Status,SHA256\n{CID},P03,Shared,{sha}\n")])
        self.assertEqual({r["revision_id"] for r in found[CID]["revisions"]}, {"P03"})

    def test_pdf_and_dwg_of_one_revision_are_no_conflict(self) -> None:
        self.file(f"p/{CID}_P01.pdf")
        self.file(f"p/{CID}_P01.dwg")
        self.run_all(folders=[str(self.tmp / "p")])
        self.assertEqual(self.data["discrepancies"], [])


class Registers(Case):
    def test_placeholder_hashes_do_not_join_containers(self) -> None:
        for value in ("n/a", "-", "0" * 64, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"):
            self.assertEqual(usable_hash(value), "")
        head = "ID,Rev,Status,SHA256,Date\n"
        found, _ = self.run_all(registers=[self.register(head + "A,P01,Shared,n/a,2024-01-01\n", "1.csv"),
                                           self.register(head + "X,P01,Shared,n/a,2024-02-01\nY,P01,Shared,n/a,2024-02-02\n", "2.csv")])
        self.assertEqual(sorted(found), ["A", "X", "Y"])

    def test_wrong_profile_is_an_error_and_a_row_without_id_is_reported(self) -> None:
        with self.assertRaisesRegex(ValueError, "Plannummer"):
            self.run_all(registers=[self.register("Plannummer;Index;Status\nA-1;a;Freigegeben\n")])
        self.assertFalse((self.tmp / "out").exists())
        found, _ = self.run_all(registers=[self.register("ID,Rev,Status\nA,P01,Shared\n,,Total\n")])
        self.assertEqual(list(found), ["A"])
        self.assertTrue(any("row_left_out" in w for w in self.data["warnings"]))

    def test_commas_in_remarks_do_not_change_the_separator(self) -> None:
        found, _ = self.run_all(registers=[self.register(
            "Plannummer;Index;Status;Bemerkung\nA-1;a;Freigegeben;EG, OG, DG, Dach, Keller, Hof, Tor, Tür, Wand, Decke\n", profile="thinkproject_de")])
        self.assertEqual(found["A-1"]["current_status"], "Published")

    def test_zero_is_a_value(self) -> None:
        path = self.tmp / "r.json"
        path.write_text(json.dumps([{"container_id": "A", "revision": 0, "status": "Shared", "level": 0}]), encoding="utf-8")
        found, _ = self.run_all(registers=[(str(path), GENERIC)])
        self.assertEqual((found["A"]["current_revision"], found["A"]["level"]), ("0", "0"))

    def test_fractions_of_a_second(self) -> None:
        self.assertEqual(normalize_timestamp("2024-01-01T10:00:00.123+02:00"), ("2024-01-01T08:00:00Z", None))


class SmallInputs(Case):
    def test_time_with_a_fraction_and_an_offset(self) -> None:
        for raw in ("2026-02-03 10:00:00.5+01:00", "2026-02-03 10:00:00+01:00", "2026-02-03T10:00:00.5+01:00"):
            self.assertEqual(normalize_timestamp(raw), ("2026-02-03T09:00:00Z", None), raw)

    def test_template_without_gates(self) -> None:
        template = self.file("own.yaml", "name: own\ngates:\n")
        reg = self.register(f"ID,Title,Rev,Status\n{CID},Plan,P01,Shared\n")
        self.assertIn(CID, self.run_all(registers=[reg], phase_template=str(template))[0])


class Anonymize(Case):
    NAMES = ("erika", "musterfrau", "beispiel", "musterbau", "musterba", "example.org", "anders")

    def test_a_role_code_in_the_author_column_is_not_a_name(self) -> None:
        reg = self.register(f"ID,Title,Rev,Status,Discipline,Author\n{CID},Shared ARC plan,P01,Shared,ARC,ARC\n{CID[:-1]}2,Roof,P01,Shared,ARC,Shared\n")
        found, _ = self.run_all(registers=[reg], anonymize=True, anon_salt="s")
        self.assertEqual((found[CID]["discipline"], found[CID]["title"]), ("ARC", "Shared ARC plan"))
        self.assertEqual(found[CID]["current_status"], "Shared")
        self.assertNotEqual(found[CID]["revisions"][0]["uploaded_by"], "ARC")

    def test_no_name_in_any_output_file(self) -> None:
        reg = self.register(
            "ID,Title,File Name,Rev,Status,Author,Originator Role,Projektleiter,Comments,Review Outcome,Remark\n"
            f"{CID},Detail,Protokoll_Musterfrau.pdf,C01,Published,Erika Musterfrau,Musterbau GmbH,Max Beispiel,"
            "\"Frau Musterfrau fragen, Musterbau kommt, post@example.org\",Approved by Erika Musterfrau,erika musterfrau\n", "plan_Musterfrau.csv")
        plan = self.file("plan.csv", f"deliverable_id,container_id,task_team,required_status\nD1,{CID},Musterbau GmbH,Published\nD2,X,Anna Anders,Shared\n")
        found, _ = self.run_all(registers=[reg], anonymize=True, anon_salt="s", midp_path=str(plan))
        self.assertIn(CID, found)
        for path in (p for p in (self.tmp / "out").rglob("*") if p.is_file()):
            text = path.read_bytes().decode("utf-8", "replace").lower()
            for name in self.NAMES:
                self.assertNotIn(name, text, path.name)

    def test_folder_with_real_names_is_refused(self) -> None:
        reg = self.register(f"ID,Rev,Status,Author\n{CID},C01,Published,Erika Musterfrau\n")
        self.run_all(registers=[reg])
        with self.assertRaisesRegex(ValueError, "new --out folder"):
            self.run_all(registers=[reg], anonymize=True, anon_salt="s")
        for _ in range(2):
            self.run_all(out="clean", registers=[reg], anonymize=True, anon_salt="s")


class History(Case):
    HEAD = "ID,Revision,Status,Date\n"

    def events(self, out: str = "out") -> list[dict]:
        lines = (self.tmp / out / "_history" / "events.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def changes(self) -> list[tuple[str, str]]:
        return [(e["from_state"], e["to_state"]) for e in self.events() if e["event_type"] == "status_changed"]

    def test_a_new_status_of_the_same_revision_is_kept(self) -> None:
        for day, status in enumerate(("WIP", "Shared", "Published", "Shared", "Published", "Published"), start=1):
            reg = self.register(self.HEAD + f"{CID},P01,{status},2026-01-05\n")
            self.run_all(registers=[reg], generated_at=f"2026-02-0{day}T08:00:00Z")
        self.assertEqual(self.changes(), [("WIP", "Shared"), ("Shared", "Published"), ("Published", "Shared"), ("Shared", "Published")])
        last = [e for e in self.events() if e["event_type"] == "status_changed"][-1]
        self.assertEqual((last["container_id"], last["revision_id"], last["timestamp"]), (CID, "P01", "2026-02-05T08:00:00Z"))

    def test_a_change_the_run_already_reports_is_not_written_twice(self) -> None:
        for status in ("Shared", "Published", "Published"):
            self.run_all(registers=[self.register(self.HEAD + f"{CID},P01,Shared,2026-01-05\n{CID},C01,{status},2026-01-09\n")])
        self.assertEqual(self.changes(), [("Shared", "Published")])

    def test_the_same_change_twice_in_one_register(self) -> None:
        rows = "".join(f"{CID},P01,{s},2026-01-0{d}\n" for d, s in enumerate(("WIP", "Shared", "WIP", "Shared"), start=1))
        for _ in range(2):
            self.run_all(registers=[self.register(self.HEAD + rows)])
        self.assertEqual(sorted(self.changes()), [("Shared", "WIP"), ("WIP", "Shared"), ("WIP", "Shared")])

    def test_a_run_without_status_or_index_loses_nothing(self) -> None:
        for status in ("WIP", "", "Shared"):
            self.run_all(registers=[self.register(self.HEAD + f"{CID},P01,{status},2026-01-05\n")])
        (self.tmp / "out" / "_history" / "cde_history.db").unlink()
        self.run_all(registers=[self.register(self.HEAD + f"{CID},P01,Published,2026-01-05\n")])
        self.assertEqual(self.changes(), [("WIP", "Shared"), ("Shared", "Published")])


class SlashDates(Case):
    def dates(self, *values: str, profile: str = GENERIC) -> list[str]:
        rows = "".join(f"{CID[:-1]}{n},P01,Shared,{v}\n" for n, v in enumerate(values))
        found, _ = self.run_all(registers=[self.register("ID,Revision,Status,Date\n" + rows, profile=profile)])
        return [found[f"{CID[:-1]}{n}"]["revisions"][0]["uploaded_at"][:10] for n in range(len(values))]

    def test_a_day_above_12_decides_for_the_column(self) -> None:
        self.assertEqual(self.dates("02/03/2026", "02/13/2026"), ["2026-02-03", "2026-02-13"])
        self.assertEqual(self.dates("02/03/2026", "13/02/2026"), ["2026-03-02", "2026-02-13"])

    def test_an_unclear_order_gives_no_date_but_a_warning(self) -> None:
        self.assertEqual(self.dates("02/03/2026", "05/05/2026"), ["", "2026-05-05"])
        self.assertTrue(any("unclear_day_month_order:02/03/2026" in w for w in self.data["warnings"]), self.data["warnings"])
        self.assertEqual(self.dates("02/03/2026", "02/13/2026", "13/02/2026"), ["", "2026-02-13", "2026-02-13"])

    def test_the_profile_can_name_the_order(self) -> None:
        own = self.tmp / "own.yaml"
        for order, day in (("month_first", "2026-02-03"), ("day_first", "2026-03-02")):
            own.write_text(f"profile_id: own\ndate_order: {order}\ncolumns:\n  container_id: [ID]\n  revision_id: [Revision]\n"
                           "  status: [Status]\n  uploaded_at: [Date]\n", encoding="utf-8")
            self.assertEqual(self.dates("02/03/2026", profile=str(own)), [day])
        own.write_text("profile_id: own\ndate_order: american\ncolumns:\n  container_id: [ID]\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "date_order"):
            self.dates("02/03/2026", profile=str(own))


class Renamed(Case):
    HEAD = "ID,Revision,Status,Date,SHA256\n"
    X, Y, Z = "a1" * 32, "b2" * 32, "c3" * 32

    def two(self, old: str, new: str) -> dict:
        found, _ = self.run_all(registers=[self.register(self.HEAD + old, "old.csv"), self.register(self.HEAD + new, "new.csv")])
        return {cid: [r["revision_id"] for r in c["revisions"]] for cid, c in found.items()}

    def test_new_revisions_follow_the_renamed_container(self) -> None:
        got = self.two(f"OLD-1,P01,Shared,2026-01-05,{self.X}\n",
                       f"NEW-1,P01,Shared,2026-02-01,{self.X}\nNEW-1,P02,Published,2026-03-01,{self.Y}\n")
        self.assertEqual(got, {"OLD-1": ["P01", "P01", "P02"]})
        self.assertEqual(self.data["containers"][0]["migrated_from_ids"], ["NEW-1"])
        self.assertEqual(self.data["containers"][0]["current_status"], "Published")

    def test_both_sources_list_both_revisions(self) -> None:
        got = self.two(f"OLD-1,P01,Shared,2026-01-05,{self.X}\nOLD-1,P02,Shared,2026-03-05,{self.Y}\n",
                       f"NEW-1,P01,Shared,2026-02-01,{self.X}\nNEW-1,P02,Shared,2026-03-01,{self.Y}\n")
        self.assertEqual(list(got), ["OLD-1"])

    def test_a_file_shared_by_two_containers_is_no_rename(self) -> None:
        # the second register lists both IDs, so NEW-1 is another container
        got = self.two(f"OLD-1,P01,Shared,2026-01-05,{self.X}\n",
                       f"OLD-1,P01,Shared,2026-02-01,{self.X}\nNEW-1,P01,Shared,2026-02-01,{self.X}\nNEW-1,P02,Shared,2026-03-01,{self.Y}\n")
        self.assertEqual(got["NEW-1"], ["P02"])
        # one data sheet under two new IDs says nothing about which of them is the old container
        got = self.two(f"OLD-1,P01,Shared,2026-01-05,{self.X}\n",
                       f"NEW-1,P01,Shared,2026-02-01,{self.X}\nNEW-2,P01,Shared,2026-02-01,{self.X}\n"
                       f"NEW-1,P02,Shared,2026-03-01,{self.Y}\nNEW-2,P02,Shared,2026-03-01,{self.Z}\n")
        self.assertEqual((got["NEW-1"], got["NEW-2"]), (["P02"], ["P02"]))


class Gates(Case):
    def gate(self, *rows: str, template: str = "iso19650_gates") -> dict:
        regs = [self.register("ID,Revision,Status,Date,Discipline,Phase\n" + row, f"r{n}.csv") for n, row in enumerate(rows)]
        self.run_all(registers=regs, phase_template=template)
        return {(g["phase"], d["discipline"]): d["state"] for g in self.res["controlling"]["gates"] for d in g["disciplines"]}

    def test_a_withdrawn_container_does_not_pass(self) -> None:
        got = self.gate(f"{CID},C01,Published,2026-01-05,ARC,Construction\n", f"{CID},C01,Withdrawn,2026-02-05,ARC,Construction\n")
        self.assertEqual(got["Construction", "ARC"], "WARN_INCOMPLETE_STATUS")
        got = self.gate(f"{CID},C01,Published,2026-01-05,ARC,Construction\n", f"{CID},C01,Withdrawn,2026-02-05,ARC,\n")
        self.assertEqual(got["Construction", "ARC"], "WARN_INCOMPLETE_STATUS")

    def test_a_gate_passed_in_an_earlier_phase_stays_passed(self) -> None:
        got = self.gate(f"{CID},P01,Shared,2026-01-05,ARC,Design\n", f"{CID},C01,Withdrawn,2026-02-05,ARC,Construction\n")
        self.assertEqual((got["Design", "ARC"], got["Construction", "ARC"]), ("PASS", "WARN_INCOMPLETE_STATUS"))

    def test_status_of_a_template(self) -> None:
        text = "template_id: own\ngates:\n  - {gate_id: G, phase: Design, required_status: %s, required_disciplines: [ARC]}\n"
        own = self.file("own.yaml", text % "shared")
        row = f"{CID},P01,Shared,2026-01-05,ARC,Design\n"
        self.assertEqual(self.gate(row, template=str(own))["Design", "ARC"], "PASS")
        own.write_text(text % "Publisched", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Publisched"):
            self.gate(row, template=str(own))


class Midp(Case):
    def plan(self, text: str, status: str = "Shared") -> dict:
        path = self.file("plan.csv", text)
        self.run_all(registers=[self.register(f"ID,Revision,Status,Date\n{CID},P01,{status},2026-01-05\n")], midp_path=str(path))
        return json.loads((self.tmp / "out" / "monitoring" / "midp_5c_report.json").read_text(encoding="utf-8"))["deliverables"][0]

    def test_csv_with_semicolons(self) -> None:
        got = self.plan(f"deliverable_id;container_id;required_status\nD-1;{CID};Shared\n")
        self.assertEqual((got["deliverable_id"], got["matched_container_id"], got["overall_pass"]), ("D-1", CID, True))

    def test_required_status(self) -> None:
        head = f"deliverable_id,container_id,required_status\nD-1,{CID},"
        self.assertFalse(self.plan(head + "Freigegeben\n")["overall_pass"])
        self.assertTrue(self.plan(head + "published\n", status="Published")["overall_pass"])
        for wrong in ("Publisched", "Archived"):
            with self.assertRaisesRegex(ValueError, f"D-1.*{wrong}"):
                self.plan(head + wrong + "\n")


class Redirect(unittest.TestCase):
    """The access token stays with the host it was given for."""

    def serve(self, target: str = "") -> tuple[str, list]:
        seen: list = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                seen.append(self.headers.get("Authorization"))
                go = target or ("/moved" if self.path != "/moved" and not last else "")
                self.send_response(302 if go else 200)
                if go:
                    self.send_header("Location", go)
                self.end_headers()
                if not go:
                    self.wfile.write(b'{"documents": []}')

            def log_message(self, *args) -> None:
                pass

        last = target == ""
        if target == "/moved":
            target, last = "", False
        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}", seen

    def test_token(self) -> None:
        with mock.patch.dict(os.environ, {"OPENCDE_BEARER_TOKEN": "t"}):
            other, seen_other = self.serve()
            first, seen_first = self.serve(other + "/x")
            self.assertEqual(fetch_opencde_readonly(first, "P"), {"documents": []})
            self.assertEqual((seen_first, seen_other), (["Bearer t"], [None]))
            same, seen_same = self.serve("/moved")
            fetch_opencde_readonly(same, "P")
            self.assertEqual(seen_same, ["Bearer t", "Bearer t"])


if __name__ == "__main__":
    unittest.main()
