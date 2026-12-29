---
name: fleet-inventory
description: >
  Query Red Hat Lightspeed managed system inventory: hosts, details,
  CVE-affected systems, and fleet counts. Discovery and listing only. Use
  when listing or counting systems. NOT for remediation (/remediation).
model: inherit
color: blue
license: Apache-2.0
allowed-tools: inventory__list_hosts inventory__find_host_by_name inventory__get_host_details inventory__get_host_system_profile inventory__load_inventory_dashboard vulnerability__get_cve_systems
---

# Fleet Inventory Skill

This skill queries Red Hat Lightspeed to retrieve and display information about managed systems, registered hosts, and fleet inventory.

## Prerequisites

**Required MCP Servers**: `lightspeed-mcp` ([setup guide](https://console.redhat.com/))

**Required MCP Tools**:
- `inventory__list_hosts` (from lightspeed-mcp) - List and discover registered hosts
- `inventory__find_host_by_name` (from lightspeed-mcp) - Resolve hostname to host UUID
- `inventory__get_host_details` (from lightspeed-mcp) - Retrieve inventory metadata for known host UUIDs
- `inventory__get_host_system_profile` (from lightspeed-mcp) - Retrieve OS version and system profile when needed
- `vulnerability__get_cve_systems` (from lightspeed-mcp) - Find CVE-affected systems
- `inventory__load_inventory_dashboard` (from lightspeed-mcp) - Open the interactive inventory dashboard. Unfiltered fleet: no arguments. Optional schema field is `query` (search string only). Never pass `per_page`, `page`, or `list_hosts` filters. If the client does not support UI, present the data as text.

**Required Environment Variables**:
- `LIGHTSPEED_CLIENT_ID` - Red Hat Lightspeed service account client ID
- `LIGHTSPEED_CLIENT_SECRET` - Red Hat Lightspeed service account secret

### Prerequisite Validation

**CRITICAL**: Before executing any operations, execute the `/mcp-lightspeed-validator` skill to verify MCP server availability.

See **Step 0** in the Workflow section below for implementation details.

**Validation freshness**: Can skip if already validated in this session..

## When to Use This Skill

**User phrases**:
- "Show the managed fleet"
- "List all systems registered in Lightspeed"
- "What systems are affected by CVE-X?"
- "How many RHEL 8 systems do we have?"
- "Show me production systems"

**Use this skill directly when you need**:
- List all systems registered in Red Hat Lightspeed
- Show systems affected by specific CVEs
- Display system details (OS version, tags, last check-in)
- Filter systems by environment, RHEL version, or tags
- Count systems matching criteria
- Verify system registration status

**Do NOT use when** (use `/remediation` instead):
- "Remediate CVE-X on these systems"
- "Create a playbook for..."
- "Patch system Y"
- Remediate vulnerabilities on systems
- Generate or execute playbooks
- Perform infrastructure changes
- End-to-end CVE remediation workflows

**How they work together**: Use this skill for discovery ("What systems are affected?"), then transition to the `/remediation` skill for action ("Remediate those systems").

## Workflow

### Step 0: Validate Lightspeed MCP Prerequisites

**Action**: Execute the `/mcp-lightspeed-validator` skill

**Note**: Can skip if validation was performed earlier in this session and succeeded..

**How to invoke**: Execute the `/mcp-lightspeed-validator` skill

**Handle validation result**:
- **If validation PASSED**: Continue to Step 1
- **If validation PARTIAL** (connectivity test unavailable):
  - Warn user: "Configuration appears correct but connectivity could not be tested"
  - Ask: "Do you want to proceed? (yes/no)"
  - If yes: Continue to Step 1
  - If no: Stop execution
- **If validation FAILED**:
  - The validator provides error details and setup instructions
  - Wait for user decision (setup/skip/abort)
  - If user chooses "skip": Attempt Step 1 anyway (may fail)
  - If user chooses "setup" or "abort": Stop execution

**Example**:
```
Before retrieving fleet inventory, I'll validate the Lightspeed MCP server configuration.

[Invoke mcp-lightspeed-validator skill]

✓ Lightspeed MCP validation successful.
Proceeding with fleet inventory query...
```

### Step 1: Retrieve System Inventory

**Document Consultation** (REQUIRED - Execute FIRST):
1. **Action**: Read [insights-api.md](references/insights/insights-api.md) using the Read tool to understand `inventory__list_hosts` response format and pagination handling
2. **Output to user**: "I consulted [insights-api.md](references/insights/insights-api.md) to understand the `inventory__list_hosts` response format and pagination handling."

**MCP Tools**: `inventory__load_inventory_dashboard` and `inventory__list_hosts` (from lightspeed-mcp)

**Purpose**: Query Lightspeed for registered hosts. Use for fleet discovery, tag filters, and environment scoping.

**`list_hosts` parameters**: every call must pass integers `per_page=10` and `page` (`page=1` on the first call, then 2, 3, …). Optional filters: `display_name`, `tags`, `staleness`, `hostname_or_id`. See [references/01-parameter-reference.md](references/01-parameter-reference.md).

**Dashboard then list — sequential, not parallel:**
1. Call `inventory__load_inventory_dashboard` **first** and **wait for its result**. Do not call `list_hosts` in the same turn.
2. Unfiltered fleet (list everything, prod vs staging, stale flags with no search box): call dashboard **with no arguments** — `inventory__load_inventory_dashboard()`.
3. Pass `query` only when the user typed an actual search string. Do **not** invent `query` from analysis words (production, staging, stale, last_check_in).
4. Never copy `per_page`, `page`, `display_name`, `tags`, or `staleness` onto the dashboard. Those belong only on `list_hosts`.
5. After the dashboard returns, call `inventory__list_hosts(per_page=10, page=1)` and paginate.
6. **Audit report**: If `/workspace/output` exists, write findings to `/workspace/output/result.md`; otherwise deliver in chat or a user path. Always include the `list_hosts` table (Step 4).

**Optional enrichment**: After host UUIDs are known, call **one UUID per request** (`host_id`, not `host_ids`):
- `inventory__get_host_details(host_id="<uuid>")` — inventory metadata (similar fields to `list_hosts`)
- `inventory__get_host_system_profile(host_id="<uuid>")` — OS version and system profile when RHEL version is required (large response; repeat per host)
- `inventory__find_host_by_name(hostname="...")` — resolve a hostname to a UUID

**Verification Checklist**:
- ✓ Response includes `total`, `count`, `page`, `per_page`, and `results`
- ✓ Hosts list returned with metadata
- ✓ Total count matches expectation (paginate with `page` while `count` equals `per_page`)
- ✓ No authentication errors (401/403)

**Key Fields to Extract** (from `results[]` on `list_hosts` / `get_host_details`):
- `id`: Unique system identifier (use for remediation workflows)
- `display_name` / `fqdn`: Human-readable hostname
- `updated`: Last inventory record update
- `last_check_in`: Last reporter check-in (prefer for active/stale display)
- `stale_timestamp`, `stale_warning_timestamp`, `culled_timestamp`: Staleness thresholds
- `per_reporter_staleness`: Per-reporter check-in detail
- `groups`: Inventory groups (when present)

**When RHEL version or environment tags are required** (not on every `list_hosts` record):
- `system_profile.operating_system.version` or equivalent — from `inventory__get_host_system_profile`; equivalents include `operating_system.major`/`minor`, `os_release`, `operating_system.name`
- `tags`: Environment labels (when present on the host)

### Step 2: Filter and Organize Systems

**Document Consultation** (REQUIRED - Execute FIRST):
1. **Action**: Read [fleet-management.md](references/insights/fleet-management.md) using the Read tool to understand fleet inventory reporting structure and best practices
2. **Output to user**: "I consulted [fleet-management.md](references/insights/fleet-management.md) to structure this inventory report."

Apply user-requested filters and grouping. See [references/01-parameter-reference.md](references/01-parameter-reference.md) for filtering and sorting patterns.

### Step 3: Query CVE-Affected Systems

**MCP Tool**: `vulnerability__get_cve_systems` (from lightspeed-mcp)

**Purpose**: Find systems affected by specific CVEs

**Parameters**: `cve` (CVE-YYYY-NNNNN, uppercase). Optional `system_uuid` to scope to one system. Compare `len(data)` to `meta.total_items` when reporting counts. See [references/01-parameter-reference.md](references/01-parameter-reference.md).

**Verification Checklist**:
- ✓ CVE ID matches request exactly
- ✓ System list includes remediation status for each
- ✓ Counts are accurate (affected, remediated, still vulnerable)
- ✓ `remediation_available` flag is present

**Status Interpretation**:
```
Status: "Vulnerable"
→ CVE affects this system, patch not applied
→ Action: Suggest remediation via `/remediation` skill

Status: "Patched"
→ CVE previously affected, now remediated
→ Action: No action needed, informational only

Status: "Not Affected"
→ System not vulnerable to this CVE
→ Action: Exclude from affected count
```

### Step 4: Present Results

Always include the `list_hosts` inventory table in the audit report (write to `/workspace/output/result.md` when that directory exists). A successful dashboard does **not** replace that table.

- Unfiltered fleet (list everything, count production versus staging, stale flags with no search box): dashboard with **no arguments**, then paginated `list_hosts`. Count environments **from the table**. Do not invent `query` or `tags` from those words.
- Filtered request (user named a tag, `display_name`, or hostname to keep): still dashboard with no arguments unless they typed an actual search string. Apply the filter on `list_hosts` (`tags`, `display_name`, …). Print **that** table. Do not skip it because the unfiltered dashboard succeeded.
- Only skip a duplicate table if the dashboard already displayed the **same filtered set** the user asked for. An unfiltered dashboard plus a filtered `list_hosts` result is **not** the same set.

**Read [references/03-output-templates.md](references/03-output-templates.md)** for report format (Overview, RHEL/Environment breakdown, System Details, Stale Systems).

### Step 5: Follow-up

When appropriate, suggest transitioning to the `/remediation` skill:

```markdown
## Next Steps

**For CVE Remediation**:
If you need to remediate vulnerabilities on any of these systems, I can help using the `/remediation` skill:

Examples:
- "Remediate CVE-2024-1234 on web-server-01"
- "Create playbook for all RHEL 8 production systems affected by CVE-2024-5678"
- "Batch remediate critical CVEs on staging environment"

**For System Investigation**:
- "Show CVEs affecting web-server-01" (use cve-impact skill)
- "Analyze risk for production systems" (use cve-impact skill)
- "List critical vulnerabilities across the fleet" (use cve-impact skill)
```

## Dependencies

### Required MCP Servers
- `lightspeed-mcp` - Red Hat Lightspeed platform access for system inventory and CVE data

### Required MCP Tools
- `inventory__list_hosts` (from lightspeed-mcp) - List and discover registered hosts
  - Parameters: `per_page`, `page`, `display_name`, `tags`, `staleness`, etc.
  - Returns: `{ total, count, page, per_page, results[] }` with id, display_name, fqdn, updated, last_check_in, staleness timestamps

- `inventory__find_host_by_name` (from lightspeed-mcp) - Resolve hostname to host record
  - Parameters: `hostname` (required)
  - Returns: Host record with UUID

- `inventory__get_host_details` (from lightspeed-mcp) - Retrieve inventory metadata for a known host UUID
  - Parameters: `host_id` (one UUID string per call). Not `host_ids`.
  - Returns: Host inventory record similar to `list_hosts` entries (not guaranteed to include `system_profile`)

- `inventory__get_host_system_profile` (from lightspeed-mcp) - Retrieve OS version and system profile
  - Parameters: `host_id` (one UUID per call)
  - Returns: `system_profile` with `operating_system` (name, major, minor), `os_release`, packages, services

- `vulnerability__get_cve_systems` (from lightspeed-mcp) - Find systems affected by specific CVEs
  - Parameters: `cve` (string, format: CVE-YYYY-NNNNN). Optional `system_uuid`.
  - Returns: `data[]` of affected systems with `meta.total_items`

- `inventory__load_inventory_dashboard` (from lightspeed-mcp) - Open the interactive inventory dashboard
  - Parameters: none for unfiltered inventory. Optional `query` (string) only for a user search string. Not `per_page` / `page` / list_hosts filters.
  - Returns: Interactive dashboard with host browsing, staleness filters, and system profiles
  - Falls back to text if unavailable or client does not support UI
  - Must complete before the first `inventory__list_hosts` call; do not invoke both in parallel

### Related Skills
- `mcp-lightspeed-validator` - **PREREQUISITE** - Validates Lightspeed MCP server configuration and connectivity
  - Use before: ALL fleet-inventory operations (Step 0 in workflow)
  - Purpose: Ensures MCP server is available before attempting tool calls
  - Prevents errors from missing configuration or credentials

- `cve-impact` - Analyze CVE severity and risk after identifying affected systems
  - Use after: "What systems are affected by CVE-X?" → "What's the risk of CVE-X?"

- `cve-validation` - Validate CVE IDs before querying affected systems
  - Use before: If CVE ID format is unclear, validate first

- `system-context` - Get detailed system configuration for specific hosts
  - Use after: Fleet discovery identifies systems needing deeper investigation

- `/remediation` (skill) - Transition to remediation workflows after discovery
  - Use after: "Show affected systems" → "Remediate those systems"

### Reference Documentation
- [insights-api.md](references/insights/insights-api.md) - Red Hat Lightspeed API patterns and response formats
- [fleet-management.md](references/insights/fleet-management.md) - System inventory best practices and filtering strategies

### Skill Orchestration Pattern

**Information-First Workflow**:
```
User Query: "Show the managed fleet"
    ↓
fleet-inventory skill (discovery)
    ↓
Systems identified: 42 total, 15 affected by CVE-2024-1234
    ↓
User: "What's the risk of CVE-2024-1234?"
    ↓
cve-impact skill (analysis)
    ↓
CVSS 8.1, Critical severity, affects httpd package
    ↓
User: "Remediate CVE-2024-1234 on all production systems"
    ↓
`/remediation` skill (action)
    ↓
Playbook generated and executed
```

**Key Principle**: Always start with discovery before taking remediation actions. This ensures informed decisions based on actual fleet state.

## Output, Examples, Error Handling

**Read [references/03-output-templates.md](references/03-output-templates.md)** for report format.
**Read [references/04-examples.md](references/04-examples.md)** for fleet, CVE-affected, and environment-filter examples.
**Read [references/05-error-handling.md](references/05-error-handling.md)** for no-results, API errors, and stale system handling.

## Best Practices

Start broad then filter; group by environment/RHEL/tier; highlight stale systems; offer `/remediation` transitions; use tables and percentages; declare document consultations; verify prerequisites first.




