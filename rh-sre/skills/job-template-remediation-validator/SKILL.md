---
name: job-template-remediation-validator
description: >
  Verify an AAP job template meets CVE remediation playbook requirements. Use
  when checking a template before /playbook-executor. NOT for AAP MCP
  connectivity (/mcp-aap-validator) or creating templates
  (/job-template-creator).
model: inherit
color: blue
license: Apache-2.0
allowed-tools: job_templates_list job_templates_retrieve projects_list inventories_list
---

# AAP Job Template Remediation Validator

This skill verifies that an AAP (Ansible Automation Platform) job template meets the requirements for executing CVE remediation playbooks as defined by the remediation skill and playbook-executor workflow.

## Prerequisites

**Required MCP Servers**: `aap-mcp-job-management`, `aap-mcp-inventory-management` ([setup guide](https://docs.redhat.com/))

**Required MCP Tools**:
- `job_templates_list` (from aap-mcp-job-management) - List job templates
- `job_templates_retrieve` (from aap-mcp-job-management) - Get template details
- `projects_list` (from aap-mcp-job-management) - Verify project exists and status
- `inventories_list` (from aap-mcp-inventory-management) - Verify inventory exists

**Required Environment Variables**:
- `AAP_MCP_SERVER` - Base URL for the MCP endpoint of the AAP server (must point to the AAP MCP gateway)
- `AAP_API_TOKEN` - AAP API authentication token

### Prerequisite Validation

**CRITICAL**: AAP MCP connectivity must be established before validation. If the caller (for example `/playbook-executor`) already ran `/mcp-aap-validator` this session, accept the prior validation and its results — do not re-invoke it. Otherwise execute `/mcp-aap-validator` first. Either way its connectivity calls — `job_templates_list(page_size=10)` and `inventories_list(page_size=10)` — satisfy this skill's initial template list (Option A/B) and Step 4.2's first inventory call; do not repeat those two calls afterwards.

**Audit report**: Provide a markdown summary. If `/workspace/output` exists, write it to `/workspace/output/result.md`; otherwise present the report in the conversation or a user-specified path.

**How to invoke**: Execute the `/mcp-aap-validator` skill

**Handle validation result**:
- **If validation PASSED**: Continue with template validation
- **If validation PARTIAL**: Warn user and ask to proceed
- **If validation FAILED**: Stop execution, provide setup instructions from validator

**Human Notification on Failure**:
If prerequisites are not met:
- ❌ "Cannot proceed: AAP MCP servers are not available"
- 📋 "Setup required: Configure AAP_MCP_SERVER and AAP_API_TOKEN environment variables"
- ❓ "How would you like to proceed? (setup now / skip / abort)"
- ⏸️ Wait for user decision

## When to Use This Skill

**Use this skill when**:
- "Does this job template support remediation playbooks?"
- "Validate job template X for CVE remediation"
- "Check if template is ready for playbook-executor"
- Before playbook-executor selects a template
- Verifying a job template before playbook execution
- Checking if a template meets remediation requirements
- Auditing existing templates for remediation readiness
- Troubleshooting "template not compatible" in playbook-executor

**Do NOT use when**:
- Validating AAP MCP connectivity → Use `/mcp-aap-validator` skill
- Creating new job templates → Use `/job-template-creator` skill
- Executing playbooks → Use `/playbook-executor` skill

## Remediation Template Requirements

This skill validates against the requirements documented in the `playbook-executor` and `job-template-creator` skills.

### Required (Must Pass)

| Requirement | Description | Validation |
|-------------|-------------|------------|
| **Inventory** | Template has inventory configured | `inventory` field present and non-null |
| **Project** | Template has project configured | `project` field present and non-null |
| **Playbook** | Template has playbook path | `playbook` field present, non-empty |
| **Credentials** | Machine credential (SSH) configured | `summary_fields.credentials` or `credentials` has at least one credential |
| **Privilege Escalation** | Required for package updates | `become_enabled` is true |
| **Ask Job Type on Launch** | Required for dry-run and run modes | `ask_job_type_on_launch` is true |

**Why Ask Job Type on Launch**: playbook-executor uses the same template for dry-run (`job_type: "check"`) and actual execution (`job_type: "run"`). Without `ask_job_type_on_launch: true`, the template is locked to one mode and you would need separate templates for check vs run.

**Example**: Template with `job_type: "check"` (default) and `ask_job_type_on_launch: true` allows launching as check for dry-run or run for execution.

### Recommended (Warnings if Missing)

| Requirement | Description | Validation |
|-------------|-------------|------------|
| **Ask Variables on Launch** | Enables dynamic CVE targeting | `ask_variables_on_launch` is true |
| **Ask Limit on Launch** | Enables host targeting at launch | `ask_limit_on_launch` is true |
| **Ask Inventory on Launch** | Enables inventory override at launch | `ask_inventory_on_launch` is true |

### Optional Context Checks

| Check | Description |
|-------|-------------|
| **Project Status** | Project exists and is synced (status "successful") |
| **Inventory Exists** | Inventory exists in AAP |
| **Playbook Path** | Path suggests remediation playbook (e.g., contains "remediation") |
| **Playbook Path Matching** | When used by playbook-executor (Scenario 3), the template's playbook path is trusted to match the playbook just created via job-template-creator |

## Workflow

### Phase 0: Validate AAP MCP Prerequisites

**Action**: Execute the `/mcp-aap-validator` skill

**Note**: Always invoke `/mcp-aap-validator`. Do **not** skip.

**Handle validation result**:
- **If validation PASSED**: Continue to Phase 1
- **If validation PARTIAL**: Warn user and ask to proceed
- **If validation FAILED**: Stop execution

### Phase 1: Obtain Job Template

**Goal**: Get the job template to validate. User may provide template ID or name.

#### Option A: User Provides Template ID

If user specifies a template ID (e.g., "42" or "template 42"):

**Always first** (even when the ID is known):

**MCP Tool**: `job_templates_list` (from aap-mcp-job-management)

**Parameters**:
- `page_size`: 10 (integer, no `search`)

If `/mcp-aap-validator` already ran this session, its connectivity `job_templates_list(page_size=10)` IS this call — skip the repeat and go straight to the retrieve.

Then retrieve:

**MCP Tool**: `job_templates_retrieve` (from aap-mcp-job-management)

**Parameters**:
- `id`: Template ID as string (e.g., `"42"`)

**Expected Output**: Full job template object with fields: `id`, `name`, `inventory`, `project`, `playbook`, `become_enabled`, `ask_variables_on_launch`, `ask_limit_on_launch`, `summary_fields` (may include `credentials`), `credentials` (array of credential IDs)

**Error Handling**:
- If 404 or template not found: Report "Template ID X not found. Verify the ID exists in AAP."
- If connection error: Report per mcp-aap-validator troubleshooting

#### Option B: User Provides Template Name or No ID

If user says "validate my remediation template" or provides a name:

**MCP Tool**: `job_templates_list` (from aap-mcp-job-management)

**Parameters** (sequential):

1. `job_templates_list(page_size=10)` with **no** `search` (same as Option A baseline).
2. When the user gave a **name** (not only “validate my template”): **required** follow-up — `job_templates_list(page_size=10, search="<user name>")`. Do not skip the search when a name was provided.
3. If the user gave **no** name: use the first list only; present matches and ask them to pick by ID or number.

**Action**: If the name search returns zero templates, report that no job template matched and ask for the template ID or exact name in AAP. If exactly one match, call `job_templates_retrieve` for that `id`. If multiple, present the list and ask the user to choose. If the API reports more items than returned (e.g. `count` greater than the page), follow `next` when the tool exposes it, or state that the list may be incomplete before asking for a selection.

### Phase 2: Validate Required Fields

**Goal**: Check each required field against the template response.

**Input**: Template object from `job_templates_retrieve`

**Validation Logic**:

```
required_checks = []
required_checks.append(("Inventory", template.get("inventory") is not None and template.get("inventory") != ""))
required_checks.append(("Project", template.get("project") is not None and template.get("project") != ""))
required_checks.append(("Playbook", template.get("playbook") is not None and len(str(template.get("playbook", "")).strip()) > 0))
required_checks.append(("Privilege Escalation", template.get("become_enabled") == True))

# Credentials: AAP API may return credentials in summary_fields.credentials or credentials array
creds = template.get("summary_fields", {}).get("credentials") or template.get("credentials") or []
has_creds = (isinstance(creds, list) and len(creds) > 0) or (isinstance(creds, dict) and creds)
required_checks.append(("Credentials", has_creds))
required_checks.append(("Ask Job Type on Launch", template.get("ask_job_type_on_launch") == True))
```

**Note**: If the AAP MCP response structure differs, adapt the field paths. Common AAP API response structures:
- `inventory`: number (ID)
- `project`: number (ID)
- `playbook`: string (path)
- `become_enabled`: boolean
- `credentials`: array of credential IDs, or `summary_fields.credentials` array of objects with `id`, `name`

### Phase 3: Validate Recommended Fields

**Validation Logic**:

```
recommended_checks = []
recommended_checks.append(("Ask Variables on Launch", template.get("ask_variables_on_launch") == True))
recommended_checks.append(("Ask Limit on Launch", template.get("ask_limit_on_launch") == True))
recommended_checks.append(("Ask Inventory on Launch", template.get("ask_inventory_on_launch") == True))
```

### Phase 4: Optional Context Verification

**Goal**: Verify referenced project and inventory exist and are usable.

**Step 4.1: Verify Project Exists and Status**

**MCP Tool**: `projects_list` (from aap-mcp-job-management)

**Parameters**:
- `page_size`: 100 (integer only; do not pass `search` or any other parameter)

**Action**: Search results for `id == template["project"]`. If found, check `status`:
- `"successful"`: ✓ Project synced, playbooks available
- `"failed"` or `"error"`: ⚠ Project sync failed - playbooks may be stale
- `"pending"` or `"running"`: ⚠ Project syncing - wait before use

**Step 4.2: Verify Inventory Exists**

**MCP Tool**: `inventories_list` (from aap-mcp-inventory-management)

**Parameters** — call `inventories_list(page_size=10)` then `inventories_list(page_size=100)`, each exactly once, with no other parameters. If `/mcp-aap-validator` already ran this session, its connectivity `inventories_list(page_size=10)` IS the first call — make only the single `inventories_list(page_size=100)` follow-up.

Do not make an extra call and do not retry with different arguments — if a call errors, report the failure and stop. Do not call `projects_playbooks_retrieve`.

**Action**: Search combined results for `id == template["inventory"]`. If found: ✓ Inventory exists. If not found: ⚠ Inventory ID not found (may be permission issue).

### Phase 5: Generate Validation Report

**Output Format**:

```markdown
# Job Template Remediation Validation Report

**Template**: {name} (ID: {id})
**Validated**: {timestamp}

## Required Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Inventory | ✓/✗ | {inventory_id} - {inventory_name or "configured"} |
| Project | ✓/✗ | {project_id} - {project_name or "configured"} |
| Playbook | ✓/✗ | {playbook_path} |
| Credentials | ✓/✗ | {count} credential(s) configured |
| Privilege Escalation | ✓/✗ | become_enabled: {value} |
| Ask Job Type on Launch | ✓/✗ | Required for dry-run + run modes |

## Recommended Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Ask Variables on Launch | ✓/⚠ | {value} |
| Ask Limit on Launch | ✓/⚠ | {value} |
| Ask Inventory on Launch | ✓/⚠ | {value} |

## Context Verification
| Check | Status | Details |
|-------|--------|---------|
| Project Exists | ✓/⚠/✗ | {status} |
| Inventory Exists | ✓/⚠/✗ | {details} |

## Overall Result
{✓ PASSED / ⚠ PASSED WITH WARNINGS / ✗ FAILED}

{If PASSED}: Template is ready for remediation playbook execution.
{If WARNINGS}: Template works but consider enabling ask_variables_on_launch and ask_limit_on_launch for flexibility.
{If FAILED}: Fix required checks before using with playbook-executor. See job-template-creator for setup guidance. If Ask Job Type on Launch fails: Enable "Prompt on Launch" for Job Type in AAP Web UI → Templates → [Template] → Edit → Options.
```

### Pass/Fail Determination

- **PASSED**: All 6 required checks pass
- **PASSED WITH WARNINGS**: All required pass, one or more recommended fail
- **FAILED**: One or more required checks fail

## Dependencies

### Required MCP Servers
- `aap-mcp-job-management` - AAP job template and execution management
- `aap-mcp-inventory-management` - AAP inventory management

### Required MCP Tools
- `job_templates_list` (from aap-mcp-job-management) - List templates
- `job_templates_retrieve` (from aap-mcp-job-management) - Get template details
- `projects_list` (from aap-mcp-job-management) - Verify project
- `inventories_list` (from aap-mcp-inventory-management) - Verify inventory

### Related Skills
- `mcp-aap-validator` - **PREREQUISITE** - Validates AAP MCP before this skill
- `playbook-executor` - **PRIMARY USER** - Uses compatible templates for execution
- `job-template-creator` - Creates templates that this skill validates

### Reference Documentation
- `playbook-executor` skill - Template compatibility requirements (Phase 1 Step 1.2, Scenario 3 validation)
- `job-template-creator` skill - Template configuration for remediation
- [AAP Job Templates](https://docs.redhat.com/en/documentation/red_hat_ansible_automation_platform/2.6/html/using_automation_execution/controller-job-templates)

## Critical: Human-in-the-Loop Requirements

This skill performs **read-only validation** only. It does not modify AAP resources or execute playbooks.

**When user input is needed**:
- **Template selection**: If multiple templates match a search, present the list and ask user to select by number or ID before proceeding
- **Template not found**: If template ID invalid, report error and ask user for correct ID or "list" to see available templates

**No confirmation required** for validation execution - the skill only reads and reports.

## Example Usage

### Example 1: Validate Template by ID

**User Request**: "Validate job template 42 for remediation"

**Skill Response**:

1. Invoke mcp-aap-validator → PASSED (do not skip)
2. Call `job_templates_list(page_size=10)` then `job_templates_retrieve(id="42")`
3. Run validation checks
4. Call `projects_list(page_size=100)`, then `inventories_list(page_size=10)` and `inventories_list(page_size=100)`
5. Output report:

```
# Job Template Remediation Validation Report

**Template**: CVE Remediation Template (ID: 42)
**Validated**: 2026-02-24

## Required Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Inventory | ✓ | 1 - Production Inventory |
| Project | ✓ | 6 - Remediation Playbooks |
| Playbook | ✓ | playbooks/remediation/remediation-template.yml |
| Credentials | ✓ | 1 credential(s) configured |
| Privilege Escalation | ✓ | become_enabled: true |

## Recommended Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Ask Variables on Launch | ✓ | true |
| Ask Limit on Launch | ✓ | true |
| Ask Inventory on Launch | ✓ | true |

## Overall Result
✓ PASSED

Template is ready for remediation playbook execution.
```

### Example 2: Template Fails - Missing Ask Job Type on Launch

**User Request**: "Validate template 20 for remediation"

**Skill Response**:

```
# Job Template Remediation Validation Report

**Template**: CVE Remediation (ID: 20)
**Validated**: 2026-02-24

## Required Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Inventory | ✓ | 1 - Production Inventory |
| Project | ✓ | 6 - Remediation Playbooks |
| Playbook | ✓ | playbooks/remediation/remediation-template.yml |
| Credentials | ✓ | 1 credential(s) configured |
| Privilege Escalation | ✓ | become_enabled: true |
| Ask Job Type on Launch | ✗ | ask_job_type_on_launch: false |

## Overall Result
✗ FAILED

Fix required: Enable "Prompt on Launch" for Job Type.
playbook-executor needs the same template for dry-run (job_type: "check") and actual execution (job_type: "run"). Without this, you would need separate templates for each mode.

To fix: AAP Web UI → Templates → [Template] → Edit → Options → ✓ Prompt on Launch → Job Type
```

### Example 3: Template Fails - Missing Privilege Escalation

**User Request**: "Check if template 15 works for remediation"

**Skill Response**:

```
# Job Template Remediation Validation Report

**Template**: General Playbook Runner (ID: 15)
**Validated**: 2026-02-24

## Required Checks
| Requirement | Status | Details |
|-------------|--------|---------|
| Inventory | ✓ | 1 - Production Inventory |
| Project | ✓ | 6 - Remediation Playbooks |
| Playbook | ✓ | playbooks/example.yml |
| Credentials | ✓ | 1 credential(s) configured |
| Privilege Escalation | ✗ | become_enabled: false |

## Overall Result
✗ FAILED

Fix required: Enable privilege escalation (become) on this template.
Remediation playbooks require sudo/root for package updates and system changes.

To fix: AAP Web UI → Templates → [Template] → Edit → Options → ✓ Enable Privilege Escalation
```

### Example 4: Invoked by Playbook-Executor

**Context**: playbook-executor filters templates and may invoke this skill to validate user-selected template before execution.

**Workflow**:
```
[playbook-executor] → User selects template ID 10
[playbook-executor] → Invoke job-template-remediation-validator with template 10
[job-template-remediation-validator] → Returns PASSED
[playbook-executor] → Proceeds with execution
```

## Best Practices

1. **Validate before execution** - Run this skill before playbook-executor when using a new or unfamiliar template
2. **Enable recommended options** - ask_variables_on_launch and ask_limit_on_launch improve flexibility
3. **Project sync** - Ensure project status is "successful" before execution
4. **Credential types** - Template should have Machine (SSH) credential; Vault optional for encrypted playbooks
5. **Naming convention** - Use descriptive names like "Remediate CVE-YYYY-NNNNN" for auditability


