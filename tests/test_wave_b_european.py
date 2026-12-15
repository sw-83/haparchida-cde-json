# SPDX-License-Identifier: Apache-2.0
"""Tests: neutral ISO 19650 default phase template, EU presets, and National Annex role packs."""

from __future__ import annotations

import unittest

from cde_json.controlling import (
    DEFAULT_PHASE_TEMPLATE,
    evaluate_delivery_controlling,
    list_builtin_phase_templates,
    load_phase_template,
)
from cde_json.models import ContainerRecord, ProjectSpine, RevisionRecord
from cde_json.normalize import NATIONAL_ANNEX_ROLE_TABLES, infer_discipline_from_container_id


class WaveBEuropeanTests(unittest.TestCase):
    def test_default_phase_template_is_neutral_iso19650_gates(self) -> None:
        self.assertEqual(DEFAULT_PHASE_TEMPLATE, "iso19650_gates")
        templates = set(list_builtin_phase_templates())
        for expected in (
            "iso19650_gates",
            "hoai_lp1_lp9",
            "riba_2020",
            "sia_112",
            "lm_vm_2023",
            "eu_dbl_lifecycle",
            "dbl_handover",
        ):
            self.assertIn(expected, templates)
            tpl = load_phase_template(expected)
            self.assertTrue(tpl.get("gates"), f"Template {expected} has no gates")

    def test_eu_dbl_lifecycle_has_no_german_lp_phases(self) -> None:
        tpl = load_phase_template("eu_dbl_lifecycle")
        phases = [g["phase"] for g in tpl["gates"]]
        self.assertNotIn("LP4", phases)
        self.assertNotIn("LP8", phases)
        self.assertIn("Permit", phases)
        self.assertIn("Handover", phases)

    def test_riba_and_sia_phase_normalization(self) -> None:
        spine = ProjectSpine(
            project_id="EU1",
            project_name="European Campus",
            generated_at="2026-12-13T00:00:00Z",
            containers=[
                ContainerRecord(
                    container_id="EU1-ARC-ZZ-01-M3-A-0001",
                    discipline="ARC",
                    current_phase="RIBA Stage 4",
                    current_status="Published",
                    revisions=[
                        RevisionRecord(
                            revision_id="C01",
                            container_id="EU1-ARC-ZZ-01-M3-A-0001",
                            cde_source_id="src",
                            source_adapter="tabular",
                            phase="RIBA Stage 4",
                            status="Published",
                        )
                    ],
                )
            ],
        )
        ctrl_riba = evaluate_delivery_controlling(spine, "riba_2020")
        stage4 = next(g for g in ctrl_riba["gates"] if g["gate_id"] == "RIBA_STAGE_4")
        arc = next(d for d in stage4["disciplines"] if d["discipline"] == "ARC")
        self.assertEqual(arc["state"], "PASS")

        spine.containers[0].current_phase = "SIA 32"
        spine.containers[0].revisions[0].phase = "SIA 32"
        ctrl_sia = evaluate_delivery_controlling(spine, "sia_112")
        p32 = next(g for g in ctrl_sia["gates"] if g["gate_id"] == "SIA_32_BAUPROJEKT")
        arc_sia = next(d for d in p32["disciplines"] if d["discipline"] == "ARC")
        self.assertEqual(arc_sia["state"], "PASS")

    def test_national_annex_role_code_packs(self) -> None:
        for pack in ("generic", "uk_na_2018", "de_din_spec_91391", "at_oenorm_a6241", "ch_sia_2051", "fr_xp_p07_150", "nl_ils"):
            self.assertIn(pack, NATIONAL_ANNEX_ROLE_TABLES)
        cid_f = "PRJ01-ORG-B1-XX-RP-F-0001"
        self.assertEqual(infer_discipline_from_container_id(cid_f, national_annex="generic"), "")
        self.assertEqual(infer_discipline_from_container_id(cid_f, national_annex="uk_na_2018"), "FM")
        self.assertEqual(infer_discipline_from_container_id(cid_f, national_annex="de_din_spec_91391"), "FIR")
        self.assertEqual(infer_discipline_from_container_id(cid_f, national_annex="ch_sia_2051"), "FIR")
        self.assertEqual(infer_discipline_from_container_id("PRJ01-ORG-B1-XX-M3-C-0001", national_annex="nl_ils"), "STR")
        self.assertEqual(infer_discipline_from_container_id("PRJ01-ORG-B1-XX-M3-CVC-0001", national_annex="fr_xp_p07_150"), "MEP")


if __name__ == "__main__":
    unittest.main()
