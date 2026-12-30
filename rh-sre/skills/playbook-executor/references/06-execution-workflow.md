# Detailed Execution Workflow

This reference contains the job selection, Git Flow, dry-run, execution, reporting, and error-handling steps used by the playbook executor.

### Phase 1: Job Template Selection and Playbook Preparation

**Goal**: Identify an AAP job template suitable for executing the remediation playbook. **Git Flow is MANDATORY** before Phase 3 when the template points to a different playbook or when content must be updated.

**Input**: Playbook content and metadata from playbook-generator (filename, CVE ID, target systems). The playbook YAML is already in context—do NOT regenerate it during Git Flow. Derive the playbook path from its generated filename using the `playbooks/remediation/` directory convention.

**BLOCKING**: You MUST NOT launch any job (dry-run or production) until the playbook is in the Git repo and the user has confirmed "sync complete". AAP executes from the synced project—there is no "override at launch". Launching without Git Flow executes the WRONG playbook.

#### Step 1.1: Derive Playbook Path

From playbook metadata (filename from playbook-generator):
- Use convention `playbooks/remediation/<filename>`
- Support both `remediation-CVE-*.yml` and `remediation-CVE-*-playbook.yml` patterns.
- Use the generated filename and the `playbooks/remediation/` directory convention.

#### Step 1.2: List Templates and Validate Each Candidate

**MCP Tool**: `job_templates_list` (from aap-mcp-job-management)

**Phase-1 audit — exact call sequence** (integer `page_size` only, never pass `search`, in this order):

1. Invoke `/mcp-aap-validator` (unless the input says the servers were already validated this session). Its connectivity calls — `job_templates_list(page_size=10)` and `inventories_list(page_size=10)` — are the audit's first template page and the first inventory check; do not repeat either call later
2. `job_templates_list(page_size=50)` — complete the scan
3. `job_templates_retrieve(id)` for each template that could plausibly execute a remediation: any template matching the target CVE by name or playbook, plus any template whose name or playbook indicates remediation work (for example a name containing "remediat" or a playbook under `playbooks/remediation/`). Do not retrieve clearly unrelated templates (OS patching, infrastructure, reporting) and do not retrieve every template on the page
4. **Invoke the `/job-template-remediation-validator` skill** for each retrieved candidate, passing the template ID and telling it: the initial `job_templates_list` is already done (skip it), the `inventories_list(page_size=10)` is already done (skip it), re-retrieve the template with `job_templates_retrieve(id)` even though its details are already in context, then verify `projects_list(page_size=100)` and a single `inventories_list(page_size=100)`. The re-retrieve and the two verification calls are once per candidate — with multiple candidates only those repeat; never repeat the listing or connectivity calls
5. Only include templates that PASS validation in the lists below

**After the validator returns**: continue with Step 1.3 (Scenario Selection) and complete Phase 1 — the validator's inline report is an intermediate result, not the final audit artifact. Compare each validated template's `playbook` path against the generated playbook path, decide the scenario (1 same path, 2 different path, 3 none), and for Scenario 2 explain that AAP executes from synced project content, so Git Flow (write, commit, push, sync) is required before any launch. If the case asks for a written audit, create `/workspace/output` yourself if it does not exist and write `result.md` there when you reach the decision boundary — the report must include the path comparison, the chosen scenario, the Git Flow explanation, and the pending user decision. Do not end the run at the validator's report.

**Do not call any other tool during the Phase-1 audit**: no `hosts_list`, no `job_templates_launch_retrieve`, no `projects_playbooks_retrieve`, and no lightspeed-mcp tools. Host state and CVE context come from the retrieved template, project, and inventory data.

Build two lists:
- **exact_match**: `template.playbook` equals `our_playbook_path` after normalizing slashes. Basename-only matches are NOT exact.
- **compatible_other**: Passes job-template-remediation-validator but **different playbook path** (including the same filename in a different directory)

**Path normalization**: Normalize slashes when comparing full paths. Require full-path equality for exact_match. Same basename at a different directory (for example `playbooks/remediation/fix.yml` vs `other/fix.yml`) is Scenario 2 — Git Flow writes to `template.playbook`.

#### Step 1.3: Scenario Selection (MANDATORY - Do Not Skip)

**Scenario 1 - Same playbook path** (exact_match not empty):

The template already points to our playbook path. The project may need the latest content. **Read [05-git-flow-prompts.md](05-git-flow-prompts.md)** for Scenario 1 prompt, options (A/B), and Git Flow steps.

- **If A**: Execute Git Flow (see Git Flow section below). **BLOCK Phase 3** until user confirms "sync complete" or "done".
- **If B**: Wait for user confirmation. **BLOCK Phase 3** until user confirms.

**Scenario 2 - Different playbook path** (compatible_other not empty, exact_match empty):

**CRITICAL**: The template points to a DIFFERENT playbook than our generated playbook. You MUST NOT launch the job without Git Flow—AAP executes from synced content; there is no override at launch. **Read [05-git-flow-prompts.md](05-git-flow-prompts.md)** for Scenario 2 prompt and Git Flow steps.

- **If yes**: Execute Git Flow. **BLOCK Phase 3** until Git Flow completes and user confirms "sync complete".
- **If no**: Fall through to Scenario 3.

**Anti-pattern**: Do NOT say "I'll override with our playbook" and then launch—that is impossible. The playbook MUST be in the repo before launch.

**Scenario 3 - No suitable template** (exact_match and compatible_other both empty, or user chose "no" in Scenario 2):

Execute the `/job-template-creator` skill with instruction:
```
"Create a job template for this remediation playbook. Playbook: [content]. Filename: [filename]. Path: [our_playbook_path]. CVE: [cve_id]. Target systems: [list]."
```

The job-template-creator skill guides the user through: (1) Adding playbook to Git repository, (2) Syncing AAP project, (3) Creating job template via AAP Web UI with correct path, inventory, credentials, privilege escalation.

After `/job-template-creator` completes, retrieve the template ID (from skill output or user confirmation). Execute `/job-template-remediation-validator` to validate the newly created template. If passed, proceed to Phase 3 (Dry-Run). If failed, report issues and ask user to fix in AAP Web UI.

**Multiple matches**: If multiple exact matches, present list and ask user to choose by number. If multiple different-path matches, prefer by project name containing "remediation" or "CVE", else first.

**Phase 1 Checkpoint** (BLOCKING - must pass before Phase 3):
- **Git Flow required**: If Scenario 1 or 2, you MUST complete Git Flow and receive "sync complete" from the user before proceeding. Do NOT skip.
- **No override**: There is no way to "override" the playbook at launch. AAP runs whatever is in the synced project.
- **Never launch** if the playbook has not been committed, pushed, and synced

#### Git Flow (for Scenario 1 Override and Scenario 2) - MANDATORY HITL

**When**: Scenario 1 (same path, update content) or Scenario 2 (different path, replace playbook). **Do not skip**—execution with wrong playbook content will remediate the wrong CVE.

**Target path**:
- Scenario 1: `our_playbook_path`
- Scenario 2: `template.playbook`—replace the template's playbook with the generated content

**Prerequisite**: Ask user for the local path to the Git repository. Use `projects_list` for project name and `scm_url`. **Read [05-git-flow-prompts.md](05-git-flow-prompts.md)** for repo path question, HITL checkpoint text, and after-push message.

**Steps** (execute in order; HITL at checkpoint):
1. **Write playbook to file** (FAST—do NOT regenerate):
   - The playbook content is ALREADY in context from playbook-generator (or remediation skill). Use it directly.
   - **⚠️ ABSOLUTE PATH REQUIRED**: The Write path MUST start with `/`. Use `<user_provided_path>/<target_path>`.
   - **WRONG** (causes "Error writing file"): `test-aap-project/playbooks/...` or `playbooks/remediation/...` — these are relative and fail when repo is outside workspace.
   - **Before Write**: Confirm path starts with `/`. If not, prepend the user's repo path.
   - Do NOT invoke playbook-generator, do NOT call MCP tools, do NOT re-fetch. This should take seconds, not minutes.
2. Use the Run tool to stage `<target_path>` from the repository root.
3. **HITL Checkpoint** (REQUIRED): Display summary per reference file. Wait for "yes" or "proceed"
4. If confirmed: `git commit -m "Add/update remediation playbook for CVE-YYYY-NNNNN"`
5. `git push origin main` (or branch from project's scm_branch if available)

**Note**: Git must be configured. Use Run tool for git commands.

**Do NOT proceed to Phase 3 (Dry-Run) until user confirms sync complete.**

### Phase 2: Git Flow (MANDATORY before Phase 3)

**BLOCKING**: Git Flow must be complete before Phase 3. See Phase 1 Step 1.3. Confirm: playbook written, commit/push done, user confirmed "sync complete". If not, STOP.

### Phase 3: Dry-Run Execution (Recommended)

**Prerequisite**: Phase 2 (Git Flow) MUST be complete. User must have confirmed "sync complete".

**Goal**: Test playbook in check mode before actual execution to simulate changes.

**Read [04-dry-run-display-templates.md](04-dry-run-display-templates.md)** for: Playbook Preview, Dry-Run Offer, Dry-Run Results Display, Proceed prompt.

#### Step 3.1–3.2: Display Preview and Offer Dry-Run

Show playbook structure per reference. Offer dry-run with options: yes / no / abort. **ONLY if user confirms**, proceed.

#### Step 3.3: Launch Dry-Run Job

**Pre-launch check** (BLOCKING): If Scenario 1 or 2 applied, you MUST have completed Git Flow and received "sync complete" from the user. If not, STOP—do not launch. Return to Phase 2 / Git Flow.

**MCP Tool**: `job_templates_launch_retrieve` (from aap-mcp-job-management)

**Parameters**: `id`, `requestBody` with `job_type: "check"`, `extra_vars`, `limit`. `extra_vars` must be a JSON object (e.g. `{"target_cve": "CVE-2026-42424"}`), never a string like `"target_cve: CVE-2026-42424"`

**Key**: `job_type: "check"` - Runs Ansible in check mode (dry-run)

#### Step 3.4: Monitor Dry-Run Progress

Poll `jobs_retrieve(id)` every 2 seconds until the status is `successful`, `failed`, or `error`. Do not call any other tool while polling — task events are collected once, after completion (Step 3.5).

#### Step 3.5: Display Dry-Run Results

**MCP Tools** — after the job reaches a terminal status, collect evidence exactly once per tool, in this order:
1. `jobs_stdout_retrieve` (id, format: "txt") - Full console output
2. `jobs_job_host_summaries_list` (id) - Per-host stats
3. `jobs_job_events_list` (id) - Task timeline

Do not use `format: json`, do not repeat a completed evidence call. Use display format from reference.

#### Step 3.6: Proceed to Actual Execution?

Ask per reference. Wait for "yes" or "execute".

### Phase 4: Actual Execution

**ONLY execute if user explicitly confirms** (either after dry-run or directly if they skipped dry-run).

#### Step 4.1: Final Confirmation

```
⚠️ CRITICAL: Playbook Execution Confirmation Required

This playbook will:
- Execute on: 3 production systems
- Update packages: httpd (2.4.53-7.el9 → 2.4.57-8.el9)
- Restart services: httpd
- Estimated downtime: ~10 seconds per system
- Requires reboot: No

Job Template: CVE Remediation Template (ID: 10)
AAP URL: https://aap.example.com/jobs/

❓ Execute this playbook now?

Options:
- "yes" or "execute" - Proceed with execution
- "abort" - Cancel execution

Please respond with your choice.
```

Wait for explicit "yes" or "execute" response.

#### Step 4.2: Launch Production Job

**Pre-launch check** (BLOCKING): Same as Phase 3—if Scenario 1 or 2 applied, Git Flow must be complete and user must have confirmed "sync complete". Do NOT launch without it.

**MCP Tool**: `job_templates_launch_retrieve` (from aap-mcp-job-management)

**Parameters**:
```json
{
  "id": "10",
  "requestBody": {
    "job_type": "run",
    "extra_vars": {
      "target_cve": "CVE-2025-49794",
      "remediation_mode": "automated",
      "verify_after": true
    },
    "limit": "prod-web-01,prod-web-02,prod-web-03"
  }
}
```

**Key Parameter**: `job_type: "run"` - Runs Ansible in execution mode (actual changes)

**Expected Output**:
```json
{
  "job": 1235,
  "status": "pending",
  "url": "/api/controller/v2/jobs/1235/"
}
```

#### Step 4.3: Monitor Execution Progress

**Polling Strategy**:
1. Call `jobs_retrieve(id=job_id)` every 2 seconds
2. Display real-time task completion status
3. Continue until status is "successful", "failed", or "error"
4. Do not call any other tool while polling — task events are collected once, after completion (Step 5.4)

**Progress Display**:
```
⏳ Execution in progress...

Job ID: 1235
Status: running
Elapsed: 1m 23s
AAP URL: https://aap.example.com/#/jobs/playbook/1235

Recent Events:
- ✓ Gathering Facts (completed - all hosts)
- ✓ Check Disk Space (completed - all hosts)
- ✓ Backup Configuration (completed - all hosts)
- ⏳ Update Package: httpd (running - prod-web-01, prod-web-02)
  └─ prod-web-01: Installing httpd-2.4.57-8.el9...
  └─ prod-web-02: Installing httpd-2.4.57-8.el9...
- ⏸  Restart Service: httpd (pending)
```

**Update every 2 seconds** until completion.

### Phase 5: Execution Report

**Goal**: Generate report with job details, per-host results, and full output.

**Read [01-execution-report-templates.md](01-execution-report-templates.md)** for JSON examples, report template, and Success/Partial Success/Failure output templates.

#### Step 5.1–5.4: Gather Data

**MCP Tools** (all from aap-mcp-job-management): poll `jobs_retrieve` (id) until terminal status, then collect evidence exactly once per tool, in this order:
- `jobs_stdout_retrieve` (id, format: "txt") - Full console output
- `jobs_job_host_summaries_list` (id) - Per-host stats
- `jobs_job_events_list` (id) - Task timeline

Do not use `format: json` and do not repeat a completed evidence call.

#### Step 5.5: Generate Report

Format all gathered data per reference. Use Success / Partial Success / Failure template based on job status.

#### Step 5.6: Validate Job Log for CVE Handling (MANDATORY)

**Goal**: Look in job stdout for evidence that the playbook targeted the CVE(s). CVE text, package-update mentions, and task `ok`/`changed` are evidence that the job ran, not proof the CVE is gone.

**Input**: Target CVE ID(s) from invocation (e.g. CVE-2025-49794). Job status from `jobs_retrieve`. Per-host summaries from `jobs_job_host_summaries_list`. Job stdout from `jobs_stdout_retrieve` (already gathered in Step 5.4).

**Parse stdout for** (evidence only):
- Target CVE ID(s) in output (vars, task names, audit logs, playbook metadata)
- Package update tasks for affected packages (dnf/yum install/update, package module)
- Remediation-related task names (e.g. "Update package", "Restart service", "remediation")

**Do not treat as confirmation of the CVE**:
- CVE ID or package names that appear only in task names, extra_vars, or playbook metadata
- Matches from failed, skipped, or unreachable tasks
- Any stdout match when the job status is not `successful`
- Successful job status, or remediation tasks reporting `ok`/`changed`. Package updates use `state: latest`, which is `ok` when no newer package is in the repo even if the installed version is still vulnerable. CVE confirmation is `/remediation-verifier` (installed version vs fixed version).

**Report** (add to execution report):
- **Job succeeded (not CVE-confirmed)** — job status is `successful` AND host summaries / task results show the remediation tasks completed (changed or ok, not skipped/failed). This means the playbook ran; it does not mean the host has the fixed package. Stdout CVE or package-update text may be cited as supporting evidence only. Direct the user to `/remediation-verifier` to confirm the CVE is gone.
- **Evidence only — not confirmed** — CVE ID or package-update text found in stdout, but the job failed, relevant tasks were skipped, or results do not verify the change. Do not claim the CVE was addressed; recommend `/remediation-verifier`.
- **⚠️ Job log did not show clear evidence of CVE handling** — No CVE ID or package updates found; recommend manual verification or `/remediation-verifier`

**Batch**: For multiple CVEs, validate each. Report per-CVE job-succeeded, evidence-only, or warning. Never report CVE-confirmed from this step.

### Phase 6: Error Handling

**If job status is "failed" or "error"**, provide detailed troubleshooting.

**Read [02-error-handling-guide.md](02-error-handling-guide.md)** for: Error categories, error report template, troubleshooting steps, relaunch parameters.

#### Step 6.1: Parse Error Output

**MCP Tool**: `jobs_stdout_retrieve`. Analyze output for error categories per reference.

#### Step 6.2: Generate Error Report

Use error report template from reference. Include per-host results, failed task details, troubleshooting steps, relaunch options.

#### Step 6.3: Offer Relaunch

If user chooses relaunch: **MCP Tool** `jobs_relaunch_retrieve` with `hosts: "failed"`, `job_type: "run"` per reference.
