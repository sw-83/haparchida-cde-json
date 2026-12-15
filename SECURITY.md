# Security & Privacy Policy

## Local-First & Read-Only Guarantees
- **Zero Cloud Telemetry:** `haparchida-cde-json` runs locally and never sends CDE metadata, project registers, or file hashes to external services. Its only network access is the optional openCDE client below.
- **Read-Only openCDE Access:** The optional `openCDE` HTTP snapshot client (`cde_json/adapters/opencde_api.py`) performs strictly `GET` requests only and reads credentials exclusively from environment variables (`OPENCDE_BEARER_TOKEN`)—never from committed config files.
- **Built-In Research Anonymization:** Use `--anonymize --anon-salt <secret>` (the salt is required; keep it secret) to deterministically pseudonymize person names, email addresses, and organization labels before sharing CDE datasets or benchmarks.
- **Read-Only Local MCP Server:** The optional stdio MCP server (`cde_json/mcp_server.py`) scopes all reads strictly to a single configured output directory and never mutates source CDEs or project files.

## Reporting a Vulnerability
Please report security issues privately via GitHub Security Advisories rather than opening a public issue with sensitive project data.
