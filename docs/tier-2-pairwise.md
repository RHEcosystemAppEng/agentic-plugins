# Create a Tier 2 pairwise submission

Does the agent give better advice when it can use your skill? You’ll test this with one support request and compare two answers. Each run is called an **arm**. The **control** answers without the skill. The **treatment** has the skill available.

[Agent Eval Harness (AEH) v1.73.0](https://github.com/fullsend-ai/agent-eval-harness/tree/v1.73.0) runs both arms. A **judge** grades each saved answer against your criteria. A second judge compares the two answers and can prefer either one or declare a tie.

## What you’ll create

Start in the folder containing `rh-basic/` and `submissions/`. In a nested repository, this is the configured `source-subdir`. The [support severity skill](../rh-basic/skills/red-hat-support-severity/SKILL.md) already exists. You’ll add **six YAML files** under `submissions/`.

```text
.
├── rh-basic/skills/red-hat-support-severity/
│   └── SKILL.md                 existing skill
└── submissions/rh-basic/red-hat-support-severity/
    ├── metadata.yaml            step 1 · name and evaluation mode
    ├── cases/
    │   └── case-001/
    │       ├── input.yaml       step 2 · request both agents see
    │       └── annotations.yaml step 2 · answer key for the judges
    ├── eval-control.yaml        step 3 · shared settings and baseline
    ├── eval.yaml                step 3 · enable the skill for a single run
    └── eval-treatment.yaml      step 3 · enable the pairwise comparison
```

The agent writes `output/result.md` during each run. You don’t create or commit that file. This example needs no external tools, so you can skip [step 4](#4-add-mock-tools-when-needed) and go straight to [validation](#5-validate-and-run). Install the [abeval command and runtime](native-plugin-publication.md#run-from-a-workstation) before validating.

Already have a submission? [Add a case](#2-write-one-user-request-and-its-grading-evidence) and keep the existing configuration.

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

**Adding a regression case?** Keep the existing profiles and create a new, unused directory under `cases/` alongside the current cases. Use the next available ID in place of `case-001`. Reuse the existing annotation keys, output paths and fixture format so the judges can read the new case. Then [validate the submission](#5-validate-and-run).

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

A **profile** is a YAML file that tells the harness how to run and grade a test. Keep the cases, model, effort and grading criteria the same so you can isolate the effect of the skill.

Read the three files in order. Each `extends` line starts with the previous file’s settings. AEH [merges judges by name and supports `!replace`](https://github.com/fullsend-ai/agent-eval-harness/blob/v1.73.0/website/reference/config/extends.md) to replace a list instead of combining it with the inherited one. Here the treatment keeps the accuracy judge and adds the comparison judge.

The harness fills in the expressions inside double braces at run time. Leave them in the YAML. The [judge reference](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/submission-formats.md#writing-judges-and-deterministic-checks) explains what each judge receives.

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

Use this step if the skill calls tools through the [Model Context Protocol (MCP)](https://modelcontextprotocol.io/). A mock tool returns a response you supply in a file, called a **fixture**, so the test can run without contacting the real service.

Follow [system-context](../submissions/rh-sre/system-context/) and the [fixture reference](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/submission-formats.md#mcp-fixtures). Both arms have the same mock tools and case data. The treatment loads the full plugin, including sibling skills. The control uses the generated `../../../rh-sre-mcp-only` directory. Leave that directory out of Git.

| File | What to provide |
|---|---|
| [Plugin declarations](../rh-sre/mcps.json) | The real MCP server name under `mcpServers`. |
| [Shared schema](../submissions/rh-sre/mcp-servers/lightspeed-mcp/schema.json) | Use that name for the directory under `submissions/<plugin>/mcp-servers/`. |
| [Case fixture](../submissions/rh-sre/system-context/cases/case-001/mock-mcps/lightspeed-mcp/fixture.json) | Supply synthetic responses as a `sequence` of `tool`, `input` and `output` entries. |
| [Expected calls](../submissions/rh-sre/system-context/cases/case-001/annotations.yaml) and [workflow check](../submissions/rh-sre/system-context/eval-control.yaml) | Check arguments, sequence, prohibited calls and approval boundaries against observed tool calls. |

Each tool advances its own response sequence. Fixture `input` documents intended arguments. The mock selects responses by tool name. Verify arguments in the judge if they matter. Cover success, missing records, malformed requests and unavailable tools. A useful negative case checks which calls the agent should skip.

## 5. Validate and run

Run from the source root after saving the files above. Set the names below to match your submission. The [installation guide](native-plugin-publication.md#run-from-a-workstation) covers the CLI and AEH runtime.

```sh
PLUGIN=rh-basic
SKILL=red-hat-support-severity
SUB="submissions/$PLUGIN/$SKILL"
SKILL_ID="$PLUGIN/$SKILL"
abeval validate skill "$PLUGIN/skills/$SKILL"
abeval validate submission "$SUB" --aeh-mode pairwise
abeval validate submission "$SUB" --aeh-mode single
abeval plan --source . --skill-id "$SKILL_ID" --tiers 1,2
```

Look for `valid: true` and the expected phases. Follow the [live trial steps](native-plugin-publication.md#live-trials) with `SKILL_ID=rh-basic/red-hat-support-severity` for this example. The tutorial uses rh-basic for local authoring. Only rh-sre has the two checked-in Konflux PipelineRuns. A different plugin needs its own [Component](native-plugin-publication.md#onboard-another-plugin).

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

A judge can prefer a clearer report even if both arms made an extra tool call that failed a required check. The CLI accepts a complete all-tie comparison under its preference rule. A configured minimum reward still applies. [CVE validation](../submissions/rh-sre/cve-validation/metadata.yaml) sets a 0.50 preference threshold and a 0.80 minimum mean reward in warning mode. [System context](../submissions/rh-sre/system-context/metadata.yaml) uses the default preference threshold without a reward floor. Check the individual AEH thresholds, CLI recommendation and blocking policy separately. A warning records a problem while allowing the run to continue.

[Evaluator scoring reference](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/submission-formats.md#evaluation-policy) · [Find a report in Konflux](evaluation-pipelines.md#retrieve-the-reports) · [How facts reach Compass](evaluation-pipelines.md#how-do-my-facts-reach-compass)
