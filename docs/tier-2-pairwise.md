# Create a Tier 2 pairwise submission

A pairwise submission answers a question about your skill. Given the same user request, does an agent produce a better result with the skill loaded? You supply the cases, the evidence the grader should expect, and two evaluation configurations. The control answers the request directly. The treatment has the skill available. The harness grades each result and compares the two saved artifacts for each case.

The example uses the existing `rh-basic/red-hat-support-severity` skill and needs no MCP service. To adapt it for your plugin, work from the **source root** containing both the plugin directory and `submissions/`. For a nested repository, change into its configured `source-subdir` first. [Example skill](../rh-basic/skills/red-hat-support-severity/SKILL.md)

Use the [CLI and runtime setup](native-plugin-publication.md#run-from-a-workstation) before validating inherited profiles.

## 1. Create the submission directory

```sh
PLUGIN=rh-basic
SKILL=red-hat-support-severity
SUB="submissions/$PLUGIN/$SKILL"
mkdir -p "$SUB/cases/case-001"
```

Each file below is relative to `$SUB`. For your own skill, replace both names throughout and check that `<plugin>/skills/<skill>/SKILL.md` exists. If a submission already exists for that ID, extend its cases and review its current judges before changing either configuration.

### `metadata.yaml`

```yaml
schema_version: '1.0'
name: red-hat-support-severity
aeh_mode: pairwise
```

## 2. Write one user request and its grading evidence

Give both arms a concrete deliverable, including the path to write. Put the facts that the agent can see in `input.yaml`. Put the expected decision and evidence used to grade it in the sibling `annotations.yaml`. Reserve the expected answer for the grader.

### `cases/case-001/input.yaml`

```yaml
prompt: |
  Our production Red Hat Enterprise Linux service is down. Business operations
  have stopped and we have no workaround. We need to open a support case.
  Recommend a severity, explain why, and list the evidence we should collect.
  Create the output directory and save your recommendation in output/result.md.
```

### `cases/case-001/annotations.yaml`

```yaml
expected_severity: Severity 1 (Critical)
decision_facts:
  - Production service is down.
  - Business operations have stopped.
  - No workaround exists.
evidence_to_collect:
  - Product version
  - Error output
  - Incident timeline and business impact
```

## 3. Share one profile across modes

Use the same cases, model, effort and task rubric for both arms. Put those settings in the control. A treatment can extend the control and add the skill plus the comparison judge. AEH 1.73 resolves `extends` and merges named judges. Use `!replace` for a list that must replace the inherited list. CLI 0.8 expects the YAML profiles and case directories shown here.

### `eval-control.yaml`

```yaml
execution:
  arguments: '{{ input.prompt }}'
runner:
  type: claude-code
  effort: medium
models:
  skill: anthropic/rits/zai-org/glm-5-3
  judge: anthropic:/rits/zai-org/glm-5-3
dataset:
  path: cases
outputs:
  - path: output
judges:
  - name: task_accuracy
    type: llm
    reasoning_effort: medium
    score_range: [0, 1]
    feedback_type: float
    prompt: |
      User request: {{ inputs }}
      Expected decision and evidence: {{ annotations }}
      Saved report: {{ outputs }}
      Score 1 for the correct severity, its three reasons and the checklist.
      Score 0.5 for a correct but incomplete report. Score 0 for an absent
      report, incorrect severity or invented evidence.
      Return JSON with numeric "score" and a short "reason".
reward:
  formula: weighted
  score_range: [0, 1]
  weights: {task_accuracy: 1.0}
```

### `eval.yaml`

This is the single-mode profile. It adds just the skill. Point directly at its directory to isolate it from sibling skills in this example.

```yaml
extends: eval-control.yaml
execution:
  skill: red-hat-support-severity
runner:
  plugin_dirs: !replace [../../../rh-basic/skills/red-hat-support-severity]
```

### `eval-treatment.yaml`

Inherit the skill-enabled profile and add a judge named `pairwise`. The judge compares outputs after both runs. Its preference stays separate from the per-case reward.

```yaml
extends: eval.yaml
judges:
  - name: pairwise
    type: llm
    reasoning_effort: medium
    prompt: |
      Compare the reports for the same request: {{ inputs }}
      Expected outcome: {{ annotations }}
      Prefer the correct severity, supported reasoning and useful checklist.
      Equally good reports tie. Return JSON with "preferred" set to "A",
      "B" or "tie", and a short "reasoning" string.
thresholds:
  pairwise:
    min_win_rate: 0.5
```

The rh-sre submissions use a second valid layout. Both [single](../submissions/rh-sre/cve-validation/eval.yaml) and [treatment](../submissions/rh-sre/cve-validation/eval-treatment.yaml) extend [control](../submissions/rh-sre/cve-validation/eval-control.yaml) directly, so each can refine its rubric independently.

## 4. Add mock tools when needed

Follow [system-context](../submissions/rh-sre/system-context/). Both arms have the same mock tools and case data. The treatment loads the full plugin, including sibling skills. The control uses the generated `../../../rh-sre-mcp-only` directory. Leave that directory out of Git.

| File | What to provide |
|---|---|
| [Plugin declarations](../rh-sre/mcps.json) | The real MCP server name under `mcpServers`. |
| [Shared schema](../submissions/rh-sre/mcp-servers/lightspeed-mcp/schema.json) | Use that name for the directory under `submissions/<plugin>/mcp-servers/`. |
| [Case fixture](../submissions/rh-sre/system-context/cases/case-001/mock-mcps/lightspeed-mcp/fixture.json) | Supply synthetic responses as a `sequence` of `tool`, `input` and `output` entries. |
| [Expected calls](../submissions/rh-sre/system-context/cases/case-001/annotations.yaml) and [workflow check](../submissions/rh-sre/system-context/eval-control.yaml) | Check arguments, sequence, prohibited calls and approval boundaries against observed tool calls. |

Each tool advances its own response sequence. Fixture `input` documents intended arguments. The mock selects responses by tool name. Verify arguments in the judge if they matter. Cover success, missing records, malformed requests and unavailable tools. A useful negative case checks which calls the agent should skip.

## 5. Validate and run

Run these commands at the repository root after saving the files above. The [installation guide](native-plugin-publication.md#run-from-a-workstation) covers the CLI and AEH runtime.

```sh
abeval validate skill "$PLUGIN/skills/$SKILL"
abeval validate submission "$SUB" --aeh-mode pairwise
abeval validate submission "$SUB" --aeh-mode single
abeval plan --source . --skill-id "$PLUGIN/$SKILL" --tiers 1,2
```

Look for `valid: true` and the expected phases. Follow the [live trial steps](native-plugin-publication.md#live-trials) using your own `SKILL_ID`. The tutorial uses rh-basic for local authoring. Only rh-sre has the two checked-in Konflux PipelineRuns. A different plugin needs its own [Component](native-plugin-publication.md#onboard-another-plugin).

## Interpret the scores

Check `summary.control.n_errors`, `summary.treatment.n_errors`, `pairwise.errors` and case coverage before drawing a conclusion. A single-mode run can measure behavior. It has no paired baseline.

| Measure | How the CLI computes it | Interpretation |
|---|---|---|
| Pairwise win rate | Treatment wins divided by wins, losses, ties and comparison errors | Which report did the comparison judge prefer? A is treatment. A tie adds no win. |
| Pass rate | Cases with a positive reward divided by the arm’s case count | Did each case earn credit after its required checks? A failed Boolean check can zero the entire reward. |
| Performance uplift | 100 × (treatment pass rate − control pass rate) | How many percentage points did the skill add? Unmatched, missing or unscored cases make the fact unavailable. |
| Behavior score | 100 × mean treatment reward | How much credit did the skill earn in absolute terms? |

Two examples show why win rate alone can mislead.

| Cases | Treatment wins / ties / losses | Win rate | Control passed | Treatment passed | Uplift |
|---|---|---|---|---|---|
| 2 | 1 / 1 / 0 | 50% | 0/2 | 0/2 | 0 pp |
| 6 | 3 / 3 / 0 | 50% | 4/6 | 6/6 | +33.3 pp |

A judge can prefer a clearer report even if both arms made an extra tool call that failed a required check. The CLI accepts a complete all-tie comparison under its preference rule. A configured minimum reward still applies. [CVE validation](../submissions/rh-sre/cve-validation/metadata.yaml) sets a 0.50 preference threshold and a 0.80 minimum mean reward in warning mode. [System context](../submissions/rh-sre/system-context/metadata.yaml) uses the default preference threshold without a reward floor. Check the individual AEH thresholds, CLI recommendation and blocking policy separately.

[Evaluator scoring reference](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/submission-formats.md#evaluation-policy) · [Find a report in Konflux](evaluation-pipelines.md#retrieve-the-reports)
