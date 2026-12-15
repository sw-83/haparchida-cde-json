# SPDX-License-Identifier: Apache-2.0
"""Tests: contract kit pin, --generated-at determinism, producer block, native card writer."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from cde_json.contract import card_check
from cde_json.contract_pin import EXPECTED_KIT_SHA256
from cde_json.pipeline import run_pipeline


class TestPhase1Phase2Cards(unittest.TestCase):
    def test_contract_kit_intact_and_pinned(self) -> None:
        self.assertEqual(card_check.verify_kit(), [])
        self.assertEqual(card_check.kit_hash(), EXPECTED_KIT_SHA256)

    def test_native_card_valid_and_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / "register.csv"
            csv_path.write_text(
                "Document ID,Title,Revision,Status,Suitability,Phase,Discipline,Level,File Name,Uploaded By,Approved By\n"
                "PRJ01-ARC-V1-01-DR-A-0101,First Floor Plan,C01,Published,A1,Stage 4,Architecture,01,PRJ01-ARC-V1-01-DR-A-0101_C01.pdf,alice@example.org,bob@example.org\n",
                encoding="utf-8",
            )
            out_a = root / "out_a"
            out_b = root / "out_b"
            fixed_ts = "2026-11-18T12:00:00Z"

            res_a = run_pipeline(
                project_id="PRJ01",
                project_name="Test Project",
                out_dir=out_a,
                registers=[(str(csv_path), "iso19650_generic")],
                generated_at=fixed_ts,
            )
            res_b = run_pipeline(
                project_id="PRJ01",
                project_name="Test Project",
                out_dir=out_b,
                registers=[(str(csv_path), "iso19650_generic")],
                generated_at=fixed_ts,
            )

            card_a = Path(res_a["files"]["card_json"])
            card_b = Path(res_b["files"]["card_json"])
            self.assertTrue(card_a.is_file())
            self.assertEqual(card_a.read_bytes(), card_b.read_bytes())

            card_data = json.loads(card_a.read_text(encoding="utf-8"))
            self.assertEqual(card_check.validate_card(card_data), [])
            self.assertEqual(card_data["producer"]["tool"], "haparchida-cde-json")
            self.assertEqual(card_data["producer"]["generated_at"], fixed_ts)
            self.assertEqual(card_data["source"]["kind"], "bundle")
            self.assertNotIn("alice@example.org", card_a.read_text(encoding="utf-8"))
            self.assertNotIn("bob@example.org", card_a.read_text(encoding="utf-8"))

            # Verify producer block in manifest & cde.json
            manifest = json.loads(Path(res_a["files"]["manifest"]).read_text(encoding="utf-8"))
            cde_doc = json.loads(Path(res_a["files"]["cde_json"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["producer"]["tool"], "haparchida-cde-json")
            self.assertEqual(cde_doc["producer"]["generated_at"], fixed_ts)

    def test_source_date_epoch_determinism(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            csv_path = root / "register.csv"
            csv_path.write_text(
                "Document ID,Title,Revision,Status\n"
                "PRJ01-ARC-V1-00-M3-A-0001,Arch Model,P01,Shared\n",
                encoding="utf-8",
            )
            old = os.environ.get("SOURCE_DATE_EPOCH")
            os.environ["SOURCE_DATE_EPOCH"] = "1763467200"
            try:
                res = run_pipeline(
                    project_id="PRJ02",
                    project_name="Epoch Test",
                    out_dir=root / "out",
                    registers=[(str(csv_path), "iso19650_generic")],
                )
            finally:
                if old is None:
                    os.environ.pop("SOURCE_DATE_EPOCH", None)
                else:
                    os.environ["SOURCE_DATE_EPOCH"] = old

            card_data = json.loads(Path(res["files"]["card_json"]).read_text(encoding="utf-8"))
            self.assertEqual(card_data["producer"]["generated_at"], "2025-11-18T12:00:00Z")
            self.assertEqual(card_check.validate_card(card_data), [])


if __name__ == "__main__":
    unittest.main()
