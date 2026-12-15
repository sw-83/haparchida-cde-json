# SPDX-License-Identifier: Apache-2.0
"""Tests: ISO 19650-4 5C MIDP/TIDP controlling and --context non-destructive feedback loop."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from cde_json.contract import card_check
from cde_json.pipeline import run_pipeline


class TestWaveCMidpAndContext(unittest.TestCase):
    def test_midp_5c_report_yaml_and_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = root / "register.csv"
            reg.write_text(
                "Document ID,Title,Revision,Status,Suitability,Phase,Discipline\n"
                "PRJ01-ARC-B1-01-DR-A-0101,First Floor Plan,C01,Published,A1,Construction,ARC\n"
                "PRJ01-STR-B1-ZZ-M3-S-0001,Structural Model,P01,WIP,S0,Construction,STR\n",
                encoding="utf-8",
            )
            midp = root / "midp.yaml"
            midp.write_text(
                "deliverables:\n"
                "  - deliverable_id: D-ARC-01\n"
                "    container_id: PRJ01-ARC-B1-01-DR-A-0101\n"
                "    task_team: ARC\n"
                "    milestone: Construction\n"
                "    required_status: Published\n"
                "    required_suitability: A1\n"
                "  - deliverable_id: D-STR-01\n"
                "    container_id: PRJ01-STR-B1-ZZ-M3-S-0001\n"
                "    task_team: STR\n"
                "    milestone: Construction\n"
                "    required_status: Published\n"
                "  - deliverable_id: D-MEP-01\n"
                "    container_id: PRJ01-MEP-B1-ZZ-M3-T-0001\n"
                "    task_team: MEP\n"
                "    milestone: Construction\n"
                "    required_status: Shared\n",
                encoding="utf-8",
            )
            res = run_pipeline(
                project_id="PRJ01",
                project_name="MIDP Test",
                out_dir=root / "out",
                registers=[(str(reg), "iso19650_generic")],
                midp_path=str(midp),
                generated_at="2026-11-18T12:00:00Z",
            )
            self.assertEqual(res["midp_5c"]["total_expected"], 3)
            self.assertEqual(res["midp_5c"]["overall_pass_count"], 1)
            self.assertTrue(Path(res["files"]["midp_5c_json"]).is_file())
            self.assertTrue(Path(res["files"]["midp_5c_md"]).is_file())

    def test_context_feedback_fills_gaps_without_overwriting_observed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = root / "register.csv"
            reg.write_text(
                "Document ID,Title,Revision,Status\n"
                "PRJ01-ARC-B1-01-DR-A-0101,,C01,Published\n",
                encoding="utf-8",
            )
            registry_file = root / "registry.json"
            registry_file.write_text(
                json.dumps({
                    "schema": "haparchida.registry/1",
                    "producer": {
                        "tool": "haparchida-aec-orchestrator",
                        "version": "0.1.0",
                        "schema": "haparchida.registry/1",
                        "generated_at": "2026-11-18T12:00:00Z",
                    },
                    "entities": [
                        {
                            "key": "container:PRJ01-ARC-B1-01-DR-A-0101",
                            "type": "container",
                            "resolved": {
                                "title": {"value": "First Floor Plan", "state": "agreed", "confidence": "high"},
                                "status": {"value": "wip", "state": "agreed", "confidence": "high"},
                            },
                            "links": [],
                        }
                    ],
                    "open_questions": [
                        {
                            "id": "Q-12345678",
                            "kind": "registry_conflict",
                            "subject": "container:PRJ01-ARC-B1-01-DR-A-0101",
                            "key": "revision",
                            "title": "Revision conflict",
                        }
                    ],
                }),
                encoding="utf-8",
            )
            res = run_pipeline(
                project_id="PRJ01",
                project_name="Context Test",
                out_dir=root / "out",
                registers=[(str(reg), "iso19650_generic")],
                context_path=str(registry_file),
                generated_at="2026-11-18T12:00:00Z",
            )
            cde_doc = json.loads(Path(res["files"]["cde_json"]).read_text(encoding="utf-8"))
            self.assertEqual(cde_doc["containers"][0]["current_status"], "Published")  # never overwritten!
            self.assertTrue(any(f["field"] == "title" and f["value"] == "First Floor Plan" for f in cde_doc["context_fills"]))
            self.assertEqual(len(cde_doc["cross_checks"]), 1)

            card = json.loads(Path(res["files"]["card_json"]).read_text(encoding="utf-8"))
            self.assertEqual(card_check.validate_card(card), [])
            self.assertIsNotNone(card["context"])
            ctx_claims = [c for s in card["subjects"] for c in s["claims"] if c["origin"] == "context"]
            self.assertTrue(any(c["key"] == "title" and c["value"] == "First Floor Plan" for c in ctx_claims))


if __name__ == "__main__":
    unittest.main()
