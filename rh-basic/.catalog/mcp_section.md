<!--
  Catalog fragment — maintain via create-collection workflow (assistant + maintainer + PR review).
  Golden sources: skills/*/SKILL.md, README.md, AGENTS.md
-->

### red-hat-security — Red Hat Security MCP

Provides CVE, advisory, and errata data directly from the Red Hat Security API.

- **CVE and advisory lookups** — used by `red-hat-cve-explainer` and `red-hat-support-severity`
- **Transport:** stdio via `npx -y mcp-remote https://security-mcp.api.redhat.com/mcp` (requires Node.js / `npx`)
- **Authentication:** Red Hat Customer Portal SSO (browser-based, no env vars required)
- **Setup:** plugin `mcp.json` mounts the server on install for tools that load it; otherwise run `/red-hat-security-mcp-setup`

**All skills fall back to `WebFetch` on public Red Hat documentation when this MCP server is unavailable.** An active Red Hat subscription is required for full dataset access.
