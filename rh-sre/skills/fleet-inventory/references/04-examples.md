# Fleet Inventory Examples

## Example 1: General Fleet Query

**User Request**: "Show the managed fleet"

1. Invoke mcp-lightspeed-validator (Step 0) → PASSED
2. Call `inventory__load_inventory_dashboard()` with **no arguments**. Wait for the result.
3. Then call `inventory__list_hosts(per_page=10, page=1)`. Do not combine this with the dashboard call.
4. Paginate: `inventory__list_hosts(per_page=10, page=2)` (keep `per_page`) until a page returns fewer than `per_page` hosts
5. Consult fleet-management.md for grouping
6. Group by environment (`groups` or `tags` when present); for RHEL version breakdown, call `inventory__get_host_system_profile(host_id="<uuid>")` per host
7. Generate Template 1 output
8. Offer next steps (CVE analysis, remediation)

## Example 2: CVE Impact Query

**User Request**: "What systems are affected by CVE-2024-1234?"

1. Invoke mcp-lightspeed-validator (Step 0) → PASSED
2. Call `vulnerability__get_cve_systems(cve="CVE-2024-1234")`
3. Compare `len(data)` to `meta.total_items`; if they differ, say the report covers only the returned subset
4. Separate vulnerable vs. patched systems
5. Generate Template 2 output
6. Suggest /remediation for next steps

## Example 3: Environment Filter

**User Request**: "Show me staging systems"

1. Invoke mcp-lightspeed-validator (Step 0) → PARTIAL
2. Ask user: "Proceed? (yes/no)" → yes
3. Call `inventory__load_inventory_dashboard()` with no arguments. Wait. Do **not** invent `query=staging`.
4. Call `inventory__list_hosts(per_page=10, page=1, tags="insights-client/owner=staging")` (adjust tag string to match your environment), or list all and filter client-side by tag. Do not put the tag on the dashboard.
5. Paginate through results with `per_page=10` and incrementing `page`
6. Include the **filtered** `list_hosts` table in the audit report (write to `/workspace/output/result.md` when that directory exists). Do not skip it because the unfiltered dashboard succeeded.
7. Group by tier (hostname patterns)
8. Generate Template 3 output

## Example 4: Hostname Lookup

**User Request**: "Find web-server-01 in the fleet"

1. Invoke mcp-lightspeed-validator (Step 0) → PASSED
2. Call `inventory__find_host_by_name(hostname="web-server-01")`
3. If inventory metadata needed, call `inventory__get_host_details(host_id="<uuid-from-step-2>")`
4. If OS version needed, call `inventory__get_host_system_profile(host_id="<uuid-from-step-2>")`
5. Present host summary
