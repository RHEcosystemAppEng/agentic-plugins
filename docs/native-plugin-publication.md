# Run Tier 1 and Tier 2 for a plugin

Use this guide from the root of the GitHub `agentic-plugins` checkout. The examples follow `rh-sre`. The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml) definitions are the live configuration for this example.

## Validate the inventory

For the fastest local check, use Podman and [Mike Farah yq](https://github.com/mikefarah/yq) v4. Read the exact runtime pins from the checkout. Registry access is required for the first pull. The validation itself needs neither a cluster nor a model key.

```sh
SRC=$(git rev-parse --show-toplevel)
cd "$SRC"
PLUGIN=rh-sre
PUSH=".tekton/$PLUGIN-push.yaml"
RUNNER=$(yq -er '.spec.params[] | select(.name == "evaluation-image") | .value' "$PUSH")
TRIAL=$(yq -er '.spec.params[] | select(.name == "trial-image") | .value' "$PUSH")
podman pull --platform linux/amd64 "$RUNNER"
```

Run the checks with the repository mounted read-only. The command stops on the first invalid skill or submission.

```sh
podman run --rm --network none --platform linux/amd64 \
  -v "$SRC:/catalog:ro" -e PLUGIN="$PLUGIN" "$RUNNER" sh -ec '
  cd /catalog
  abeval --version
  abeval runtime check
  for file in "$PLUGIN"/skills/*/SKILL.md; do
    test -f "$file"
    dir=${file%/SKILL.md}
    name=${dir##*/}
    echo "$PLUGIN/$name"
    abeval validate skill "$dir"
    abeval validate submission "submissions/$PLUGIN/$name"
  done'
```

Expect a passing structure check and `valid: true` for each submission. This checks the default mode. For a single-mode test and a new submission, use the [authoring tutorial](tier-2-pairwise.md). The example covers 13 submissions and 32 cases. The prepared manifest determines the inventory for a particular build.

## Run from a workstation

For a native install, use Git and uv. This installs the CLI from the maintained evaluator branch in a dedicated environment outside the catalog and installs its pinned Agent Eval Harness (AEH) runtime.

```sh
ENV_DIR=$(mktemp -d)
uv venv --python 3.12 "$ENV_DIR/venv"
. "$ENV_DIR/venv/bin/activate"
uv pip install 'abevalflow[llm,runner] @ git+https://github.com/RHEcosystemAppEng/agentic_eval_flow.git@skill-evaluator'
abeval --version
abeval runtime install
abeval runtime check
```

With the CLI on your path, run from the catalog root. Choose a fresh output directory for each run.

```sh
OUT=$(mktemp -d)
SKILL_ID=rh-sre/cve-validation
abeval plan --source . --skill-id "$SKILL_ID" --tiers 1,2
abeval run --source . --skill-id "$SKILL_ID" --tiers 1 --output "$OUT/static"
```

Read `$OUT/static/run.json` and `$OUT/static/reports/scorecard.md`. The native install includes core Tier 1 checks. Install [Skillsaw and SkillSpector](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/cli.md#tier-1-scanners) on `PATH` for their additional observations or use the runner image.

### Live trials

The CLI runs locally. Harbor creates temporary trial pods on the **workload cluster**. Use the workload kubeconfig and confirm its namespace and permissions before running. Trial pods must be able to pull `$TRIAL`. Both the workstation and the pods need access to the chosen model endpoints. Model calls consume quota.

Use the approved credential mechanism to set `ABEVAL_LLM_API_KEY`, `ABEVAL_AGENT_API_KEY` and `ABEVAL_JUDGE_API_KEY` in the local environment. Set `ABEVAL_KUBECONFIG` to the workload kubeconfig path. Local keys do not populate the workload Secret. The example below reads the remaining settings from the same push file as the build.

```sh
export ABEVAL_NAMESPACE=agentic-plugins-evaluation
export ABEVAL_TRIAL_IMAGE="$TRIAL"
ABEVAL_CREDENTIALS_SECRET=$(yq -er '.spec.params[] | select(.name == "workload-credentials-secret") | .value' "$PUSH")
ABEVAL_LLM_MODEL=$(yq -er '.spec.params[] | select(.name == "llm-model") | .value' "$PUSH")
ABEVAL_AGENT_BASE_URL=$(yq -er '.spec.params[] | select(.name == "agent-api-base") | .value' "$PUSH")
ABEVAL_LLM_BASE_URL=$(yq -er '.spec.params[] | select(.name == "llm-api-base") | .value' "$PUSH")
export ABEVAL_CREDENTIALS_SECRET ABEVAL_LLM_MODEL ABEVAL_AGENT_BASE_URL ABEVAL_LLM_BASE_URL
export ABEVAL_JUDGE_BASE_URL="$ABEVAL_LLM_BASE_URL"
abeval doctor --source . --skill-id "$SKILL_ID" --tiers 1,2 --skill-review --submission-review on
```

After preflight succeeds, run the two tiers on a clean checkout. The example runs the six CVE cases in both arms. The [score guide](tier-2-pairwise.md#interpret-the-scores) explains how to interpret the report.

```sh
abeval run --source . --revision "$(git rev-parse HEAD)" --skill-id "$SKILL_ID" \
  --tiers 1,2 --aeh-mode pairwise --n-concurrent 2 \
  --skill-review --submission-review on --output "$OUT/live"
jq '{summary, pairwise: (.pairwise | del(.per_case))}' "$OUT/live/reports/report.json"
```

These are local results. A Konflux build supplies the trusted source, image binding, OCI attachment and signed provenance required for policy and downstream publication.

## Choose the model

| Role | Setting in rh-sre | Location |
|---|---|---|
| Claude Code agent | `anthropic/rits/zai-org/glm-5-3` | `models.skill` in [eval-control.yaml](../submissions/rh-sre/cve-validation/eval-control.yaml) |
| Per-case and pairwise judges | `anthropic:/rits/zai-org/glm-5-3` | `models.judge` in the same profile. Keep the colon. |
| Skill and submission reviews | `rits/zai-org/glm-5-3` | Push parameter `llm-model`. The push enables both reviews. |

The treatment and single-mode files inherit the control settings. Change the shared model in the control file to keep comparisons fair. Leave `aeh-model-override` and `aeh-judge-model-override` unset unless you intend to override every submission. Check for local `ABEVAL_MODEL` and `ABEVAL_JUDGE_MODEL` overrides too. A model listing alone cannot establish permission to call the model.

## Request Tier 2

1. Open a GitHub PR against `main`. The scoped PR build runs Tier 1. A change under `rh-sre/` or `submissions/rh-sre/` selects the plugin. The [event expression](../.tekton/rh-sre-pull-request.yaml) lists shared paths. A docs-only change does not match.
2. Add the exact label `evaluate` **before merge** to request behavioral trials. Labeling a PR does not change the PR build’s explicit Tier 1 selection.
3. After merge, find the push build for the merged SHA. The pinned selector matches the repository, target branch and merge commit. A successful lookup without a labeled match selects Tier 1. Lookup errors fail the selector.
4. [Check the PipelineRun and evidence](evaluation-pipelines.md). Verify `EVALUATION_TIERS` equals `1,2` before interpreting the scores.

## Onboard another plugin

| Check | Example and owner |
|---|---|
| Source identity | [Root catalog](../catalog-info.yaml), [system](../system.yaml), [plugin Location](../rh-sre/catalog-info.yaml), [plugin entity](../rh-sre/rh-sre-plugin.yaml), [instructions](../rh-sre/AGENTS.md) and [MCP declarations](../rh-sre/mcps.json). Register referenced entities in Compass. |
| Skills | Pair each [SKILL.md](../rh-sre/skills/cve-validation/SKILL.md) with its [entity](../rh-sre/skills/cve-validation/catalog-info.yaml) and a same-named [submission](../submissions/rh-sre/cve-validation/). |
| Build | Provide a Component and ImageRepository, Pipelines as Code registration, build service account, clone and registry access, CA trust, shared storage and the [content Containerfile](../containers/plugin/Containerfile). |
| Credentials | Build namespace needs Compass read access, the review/judge Secret (`api-key`) and the workload kubeconfig Secret (`kubeconfig`). The workload namespace needs provider SDK keys such as `ANTHROPIC_API_KEY`. These Secrets can have the same name in different clusters. |
| Policy | Agree on approved source, candidate repository, producer and image digests, markets and evidence checks with the managed team before enabling builds. |

Use the [internal developer runbook](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md) to render and review a new Component. Compare the preview against the actual GitHub files before activation. The renderer uses `-pull_request.yaml` while this checkout uses `-pull-request.yaml`. Keep one PR definition and match its path filters. For CLI 0.8 set `evaluation_persist: ''` in the developer configuration. Check both generated invocations for `persist: ''`.
