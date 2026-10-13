<!--
  Catalog fragment — maintain via create-collection workflow (assistant + maintainer + PR review).
  Golden sources: skills/*/SKILL.md, README.md, AGENTS.md
-->

### Prerequisites

- Claude Code CLI or IDE extension (if using Claude Code)
- Node.js with `npx` on PATH (Security MCP uses `npx mcp-remote`)
- A Red Hat account ([console.redhat.com](https://console.redhat.com)) for browser SSO

Skills fall back to WebFetch on public Red Hat documentation if the MCP server is not configured.

### Environment setup

No environment variables are required for this pack's MCP server. Authentication uses Red Hat Customer Portal browser SSO.

### Installation (Lola)

From a checkout of this repository, install the pack with [Lola](https://github.com/LobsterTrap/lola):

```bash
lola install -f rh-basic
```

The module is declared in **`marketplace/rh-agentic-collection.yml`** ([agentic-catalog](https://gitlab.cee.redhat.com/ai5-marketplace/agentic-plugins)) (`path: rh-basic`). See the root [README.md](../../README.md) for marketplace setup.

### Installation (Claude Code)

```bash
lola install -f rh-basic -a claude-code
```

### Installation (Cursor)

```bash
lola install -f rh-basic -a cursor
```

### MCP configuration

Server definitions live in **`mcps.json`** at the pack root and use stdio `npx mcp-remote`:

- `red-hat-security` -> `npx -y mcp-remote https://security-mcp.api.redhat.com/mcp`

Tools that load plugin `mcp.json` (including Codex) mount this on install. If your tool does not, run `/red-hat-security-mcp-setup` to merge the same stdio entry into project or user config, then complete browser SSO on the first tool call.
