# SPDX-License-Identifier: Apache-2.0
"""Synthetic scale benchmark with native buildingSMART openCDE input."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import time

from cde_json import __version__
from cde_json.pipeline import run_pipeline


def _make_scale_opencde(path: Path, n_containers: int = 1000, revs_per_container: int = 3, n_bcf: int = 200) -> None:
    disciplines = ["ARC", "STR", "MEP", "FIR"]
    statuses = [("WIP", "S0"), ("Shared", "S3"), ("Published", "A1")]
    docs = []
    for i in range(n_containers):
        disc = disciplines[i % len(disciplines)]
        cid = f"BM01-{disc}-B1-01-DR-{disc[0]}-{i:04d}"
        for r in range(revs_per_container):
            st, suit = statuses[min(r, len(statuses) - 1)]
            sha = hashlib.sha256(f"{cid}:R{r}".encode("utf-8")).hexdigest()
            docs.append(
                {
                    "document_id": cid,
                    "version_id": f"{cid}-v{r+1}",
                    "version_number": f"P01.{r+1:02d}" if r < 2 else "C01",
                    "title": f"Synthetic Drawing {i:04d}",
                    "creation_date": f"2026-04-{(r % 25) + 1:02d}T09:00:00Z",
                    "creation_author": f"Org_{disc}",
                    "file_description": {"name": f"{cid}_R{r+1}.pdf", "size_in_bytes": 512000, "sha256": sha},
                    "document_metadata": [
                        {"name": "status", "value": st},
                        {"name": "suitability", "value": suit},
                        {"name": "discipline", "value": disc},
                        {"name": "phase", "value": "LP5"},
                        {"name": "document_type", "value": "Drawing"},
                    ],
                }
            )
    topics = []
    for j in range(n_bcf):
        cid = f"BM01-{disciplines[j % 4]}-B1-01-DR-{disciplines[j % 4][0]}-{j:04d}"
        topics.append(
            {
                "guid": f"bcf-scale-{j:04d}",
                "title": f"Synthetic Coordination Issue {j:04d}",
                "topic_status": "Open" if j % 3 else "Closed",
                "priority": "High" if j % 5 == 0 else "Normal",
                "stage": "LP5",
                "creation_date": "2026-04-15T10:00:00Z",
                "creation_author": "PM_Core",
                "assigned_to": f"Org_{disciplines[j % 4]}",
                "linked_container_ids": [cid],
                "affected_ifc_guids": [f"IfcGuidScale{j:08d}"],
            }
        )
    path.write_text(json.dumps({"opencde_version": "1.0", "project_id": "BM01", "documents": docs, "bcf_topics": topics}), encoding="utf-8")


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        oc_path = tmp_path / "opencde_scale_1000.json"
        _make_scale_opencde(oc_path, n_containers=1000, revs_per_container=3, n_bcf=200)
        raw_bytes = oc_path.stat().st_size

        t0 = time.perf_counter()
        res = run_pipeline(
            project_id="BM01",
            project_name="Native openCDE Scale Benchmark (1,000 Containers / 3,000 Revisions / 200 BCF)",
            out_dir=tmp_path / "out",
            opencde_files=[str(oc_path)],
            phase_template="hoai_lp1_lp9",
            emit_jsonld=False,
        )
        elapsed_s = time.perf_counter() - t0

        overview_bytes = Path(res["files"]["overview_md"]).stat().st_size
        dna_bytes = Path(res["files"]["dna_json"]).stat().st_size
        manifest_bytes = Path(res["files"]["manifest"]).stat().st_size

        report = [
            "# Benchmark Report — `haparchida-cde-json` (openCDE input at scale)",
            "",
            f"Synthetic buildingSMART openCDE Documents API and BCF API input, converted with `haparchida-cde-json` {__version__} on {time.strftime('%Y-%m-%d')}. It measures speed and size, not conformance with a standard.",
            "",
            "| Metric | Measured Value |",
            "| :--- | ---: |",
            "| Synthetic Containers | 1,000 |",
            "| Synthetic Revisions | 3,000 |",
            "| Synthetic BCF Issues | 200 |",
            f"| Input openCDE Snapshot Size | {raw_bytes / 1024:.1f} KB |",
            f"| End-to-End Pipeline Runtime (JSON + Ledger + SQLite + Graph + KPIs + Chunks) | **{elapsed_s:.2f} s** |",
            f"| `00_Project_Overview.md` Executive Briefing Size | {overview_bytes / 1024:.1f} KB ({raw_bytes / max(1, overview_bytes):.1f}x compression) |",
            f"| `bm01.dna.json` (DBL Project DNA) Size | {dna_bytes / 1024:.1f} KB |",
            f"| `00_project_manifest.json` Size | {manifest_bytes / 1024:.1f} KB |",
            f"| Graph Nodes / Edges | {res['graph']['nodes']} / {res['graph']['edges']} |",
            f"| Append-Only Lifecycle Events Recorded | {res['ledger']['total_events']} |",
            "",
        ]
        report_path = repo_root / "benchmarks" / "BENCHMARK_REPORT.md"
        report_path.write_text("\n".join(report), encoding="utf-8")
        print("\n".join(report))


if __name__ == "__main__":
    main()
