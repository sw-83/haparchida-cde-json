# SPDX-License-Identifier: Apache-2.0
"""Optional local read-only stdio MCP server.

Strictly read-only, zero cloud calls, scoped to a single converted haparchida-cde-json output folder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class CdeReadOnlyBackend:
    """Decoupled read-only adapter backend."""

    def __init__(self, output_dir: str | Path) -> None:
        self.root = Path(output_dir).resolve()
        manifest_path = self.root / "00_project_manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Missing 00_project_manifest.json in {self.root}")
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        cde_files = sorted(self.root.glob("*.cde.json"))
        if not cde_files:
            raise FileNotFoundError(f"Missing *.cde.json in {self.root}")
        self.spine = json.loads(cde_files[0].read_text(encoding="utf-8"))

    def get_project_manifest(self) -> dict[str, Any]:
        return self.manifest

    def query_containers(
        self,
        phase: str | None = None,
        discipline: str | None = None,
        status: str | None = None,
        cde_source: str | None = None,
    ) -> list[dict[str, Any]]:
        results = []
        for c in self.spine.get("containers", []):
            if phase and c.get("current_phase") != phase:
                continue
            if discipline and c.get("discipline") != discipline:
                continue
            if status and c.get("current_status") != status:
                continue
            if cde_source and cde_source not in c.get("cde_sources", []):
                continue
            results.append(
                {
                    "container_id": c["container_id"],
                    "title": c.get("title", ""),
                    "discipline": c.get("discipline", ""),
                    "current_phase": c.get("current_phase", ""),
                    "current_status": c.get("current_status", ""),
                    "current_revision": c.get("current_revision", ""),
                    "cde_sources": c.get("cde_sources", []),
                    "discrepancy_count": len(c.get("discrepancies", [])),
                }
            )
        return results

    def get_container_lineage(self, container_id: str) -> dict[str, Any]:
        for c in self.spine.get("containers", []):
            if c.get("container_id") == container_id:
                return c
        return {"error": f"Container not found: {container_id}"}

    def get_lifecycle_kpis(self) -> dict[str, Any]:
        return self.manifest.get("kpis_summary", {})

    def trace_artifact_context(self, id_or_sha256: str) -> dict[str, Any]:
        needle = id_or_sha256.strip().lower()
        for c in self.spine.get("containers", []):
            if c.get("container_id", "").lower() == needle or c.get("current_sha256", "").lower().startswith(needle):
                linked_issues = [
                    b for b in self.spine.get("bcf_issues", [])
                    if c["container_id"] in b.get("linked_container_ids", [])
                ]
                return {
                    "container": c,
                    "linked_bcf_issues": linked_issues,
                    "linked_haparchida_artifacts": c.get("linked_haparchida_artifacts", {}),
                }
        return {"error": f"No container matched: {id_or_sha256}"}


def run_stdio_mcp(output_dir: str | Path) -> None:
    """Launch local stdio FastMCP server exposing strictly read-only CDE tools."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore
    except ImportError as exc:
        raise RuntimeError("MCP server requires optional dependency 'mcp' (pip install .[mcp])") from exc

    backend = CdeReadOnlyBackend(output_dir)
    mcp = FastMCP("haparchida-cde-json")

    @mcp.tool()
    def get_project_manifest() -> dict[str, Any]:
        """Return runtime project manifest, discovered vocabulary, and column conservation audit."""
        return backend.get_project_manifest()

    @mcp.tool()
    def query_containers(
        phase: str = "",
        discipline: str = "",
        status: str = "",
        cde_source: str = "",
    ) -> list[dict[str, Any]]:
        """Filter CDE containers by phase, discipline, ISO 19650 status, or CDE source."""
        return backend.query_containers(
            phase=phase or None,
            discipline=discipline or None,
            status=status or None,
            cde_source=cde_source or None,
        )

    @mcp.tool()
    def get_container_lineage(container_id: str) -> dict[str, Any]:
        """Return full revision timeline, multi-CDE migrations, corrections, and discrepancies for one container."""
        return backend.get_container_lineage(container_id)

    @mcp.tool()
    def get_lifecycle_kpis() -> dict[str, Any]:
        """Return project-level delivery completeness, open BCF blockers, and discrepancy KPIs."""
        return backend.get_lifecycle_kpis()

    @mcp.tool()
    def trace_artifact_context(id_or_sha256: str) -> dict[str, Any]:
        """Trace a container ID or SHA-256 across linked IFC, VectorPDF, PDF-Markdown, Outlook-Markdown, and BCF issues.

        BCF issues come back one record per source (`cde_source_id`, `source_adapter`); the same topic
        reported by two sources is two records and is not merged."""
        return backend.trace_artifact_context(id_or_sha256)

    mcp.run(transport="stdio")
