# SPDX-License-Identifier: Apache-2.0
"""Command-line interface for haparchida-cde-json (`python -m cde_json` / `cde-json`)."""

from __future__ import annotations

import argparse
import json
import sys

from cde_json.adapters.tabular import list_builtin_profiles
from cde_json.ledger import read_history_summary
from cde_json.pipeline import run_pipeline


def parse_register_arg(val: str) -> tuple[str, str]:
    """Parse PATH[:PROFILE] safely across macOS/Linux and Windows drive letters (e.g., C:\\dir\\file.csv)."""
    if ":" in val and not val.endswith(":"):
        path_part, profile_part = val.rsplit(":", 1)
        # Do not split Windows drive letter `C:\path\to\file.csv` when no `:profile` suffix was given
        if len(path_part) > 1 and "/" not in profile_part and "\\" not in profile_part:
            return path_part, profile_part
    return val, "iso19650_generic"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cde-json",
        description="Universal CDE metadata-to-JSON converter & semantic building lifecycle spine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_conv = sub.add_parser("convert", help="Convert CDE sources into Canonical JSON, ledger, graph, and dashboards.")
    p_conv.add_argument("--project-id", default="PRJ01", help="Canonical project ID.")
    p_conv.add_argument("--project-name", default="Unnamed Project", help="Human-readable project name.")
    p_conv.add_argument("--register", action="append", default=[], help="Tabular register as PATH[:PROFILE] (repeatable).")
    p_conv.add_argument("--folder", action="append", default=[], help="ISO 19650 / studio folder to scan (repeatable).")
    p_conv.add_argument("--opencde", action="append", default=[], help="Native buildingSMART openCDE JSON snapshot (repeatable).")
    p_conv.add_argument("--bcf", action="append", default=[], help="BCF-XML .bcf/.bcfzip archive (repeatable).")
    p_conv.add_argument("--icdd", action="append", default=[], help="ISO 21597 .icdd archive (repeatable).")
    p_conv.add_argument("--id-map", default=None, help="Optional YAML mapping old container IDs across CDE handovers.")
    p_conv.add_argument("--link-workspace", default=None, help="Sibling haparchida-* output folder for metadata matching & correction.")
    p_conv.add_argument(
        "--phase-template",
        default="iso19650_gates",
        help="Phase-gate template (iso19650_gates | hoai_lp1_lp9 | riba_2020 | sia_112 | lm_vm_2023 | eu_dbl_lifecycle | dbl_handover | YAML path).",
    )
    p_conv.add_argument("--profile", choices=["compact", "jsonld-icdd"], default="compact", help="Emit AI-Compact only or also ISO 21597 JSON-LD.")
    p_conv.add_argument("--anonymize", action="store_true", help="Pseudonymize person names, emails, and orgs deterministically.")
    p_conv.add_argument("--anon-salt", default=None, help="Your own secret salt for name hashes; required by --anonymize. Without it, cards carry actor roles only.")
    p_conv.add_argument("--generated-at", default=None, help="Fixed RFC 3339 timestamp for deterministic output (falls back to SOURCE_DATE_EPOCH).")
    p_conv.add_argument("--midp", default=None, help="Optional ISO 19650-4 MIDP/TIDP schedule (.yaml or .csv) for 5C delivery controlling.")
    p_conv.add_argument("--context", default=None, help="Optional haparchida.registry/1 file for non-destructive cross-tool context fills & checks.")
    p_conv.add_argument("--out", "-o", required=True, help="Output directory.")

    p_hist = sub.add_parser("history", help="Inspect accumulated append-only lifecycle history.")
    p_hist.add_argument("--history-dir", required=True, help="Path to _history directory.")
    p_hist.add_argument("--container-id", default=None, help="Optional filter by container ID.")

    sub.add_parser("profiles", help="List built-in declarative YAML vendor profiles.")

    p_mcp = sub.add_parser("mcp", help="Launch optional local read-only stdio MCP server.")
    p_mcp.add_argument("--output-dir", required=True, help="Converted haparchida-cde-json output directory.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "profiles":
        print(json.dumps({"builtin_profiles": list_builtin_profiles()}, indent=2))
        return 0

    if args.command == "history":
        summary = read_history_summary(args.history_dir, container_id=args.container_id)
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    if args.command == "mcp":
        from cde_json.mcp_server import run_stdio_mcp

        run_stdio_mcp(args.output_dir)
        return 0

    if args.command == "convert":
        regs = [parse_register_arg(r) for r in args.register]
        try:
            result = run_pipeline(
                project_id=args.project_id,
                project_name=args.project_name,
                out_dir=args.out,
                registers=regs,
                folders=args.folder,
                opencde_files=args.opencde,
                bcf_files=args.bcf,
                icdd_files=args.icdd,
                id_map_path=args.id_map,
                link_workspace=args.link_workspace,
                phase_template=args.phase_template,
                emit_jsonld=(args.profile == "jsonld-icdd"),
                anonymize=args.anonymize,
                anon_salt=args.anon_salt,
                generated_at=args.generated_at,
                midp_path=args.midp,
                context_path=args.context,
            )
        except (ValueError, FileNotFoundError) as exc:
            # Invalid input (e.g. --project-id "..", malformed MIDP); YAML messages span several lines, so join them.
            print("error: " + " ".join(str(exc).split()), file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
