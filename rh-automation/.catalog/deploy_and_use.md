<!--
  Catalog fragment — maintain via create-collection workflow (assistant + maintainer + PR review).
  Golden sources: skills/*/SKILL.md, README.md, AGENTS.md
-->

### Prerequisites

- Claude Code CLI or IDE extension (if using Claude Code)
- Ansible Automation Platform **controller** reachable over HTTPS from the workstation running the assistant
- API token with permissions appropriate for job, inventory, configuration, security, monitoring, and user APIs used by the plugin

### Environment setup

The six AAP servers in **`mcps.json`** are local stdio proxies (`python3 ${PLUGIN_ROOT}/scripts/aap-proxy.py --target aap`) to one controller. **Names must match `mcps.json` exactly.** Requires `python3` on `PATH` and an MCP client that expands `${PLUGIN_ROOT}`.

```bash
export AAP_MCP_SERVER="your-aap-controller-hostname.example.com"
export AAP_API_TOKEN="your-controller-api-token"
```

Do **not** commit real hostnames or tokens; **`mcps.json`** must keep **`${AAP_MCP_SERVER}`** and **`${AAP_API_TOKEN}`** placeholders only.

### Installation (Lola)

```bash
lola install -f rh-automation
```

Module path: **`rh-automation`** in **`marketplace/rh-agentic-collection.yml`** ([agentic-catalog](https://github.com/RHEcosystemAppEng/agentic-catalog)). See the root [README.md](../../README.md) for marketplace setup.

### Installation (Claude Code)

```bash
lola install -f rh-automation -a claude-code
```

### Installation (Cursor)

```bash
lola install -f rh-automation -a cursor
```

### MCP configuration

Six stdio MCP servers are listed under **`mcpServers`** in **`mcps.json`** (job, inventory, configuration, security-compliance, system-monitoring, user-management). Each runs **`aap-proxy.py --target aap`**, which calls **`https://${AAP_MCP_SERVER}/...`** with **`AAP_API_TOKEN`**. The client entry has no Bearer header. Skills wrap these servers—do not call them directly from the assistant.
