# Run Tier 1 and Tier 2 for a plugin

Run these examples from the root of the GitHub `agentic-plugins` checkout. The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml) files define the rh-sre builds. To reproduce a build, read both files at its source revision.

Choose the [container check](#validate-the-inventory) to validate the packaged skills, or the [native CLI](#run-from-a-workstation) to work on one skill. The two paths are independent.

## Validate the inventory

Use [Podman](https://podman.io/docs/installation) to run the evaluator in a container and [Mike Farah yq](https://github.com/mikefarah/yq) v4 to read YAML. Read the exact runtime pins from the checkout. Registry access is required for the first pull. The validation itself needs neither a cluster nor a model key.

```sh
SRC=$(git rev-parse --show-toplevel)
cd "$SRC"
PLUGIN=rh-sre
PUSH=".tekton/$PLUGIN-push.yaml"
RUNNER=$(yq -er '.spec.params[] | select(.name == "evaluation-image") | .value' "$PUSH")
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

Expect a passing structure check and `valid: true` for each submission. This checks the default mode. For a new submission, [validate each profile separately](tier-2-pairwise.md#5-validate-and-run). The example covers 13 submissions and 32 cases. The prepared manifest determines the inventory for a particular build.

## Run from a workstation

Use Git and [uv](https://docs.astral.sh/uv/), a Python environment and package manager. These commands install [abeval](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/README.md), the command-line tool for validation and evaluation, in a temporary environment. The runtime installer sets up [Agent Eval Harness (AEH) v1.73.0](https://github.com/fullsend-ai/agent-eval-harness/tree/v1.73.0) to run the test cases.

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
SKILL_ID=rh-sre/system-context
abeval plan --source . --skill-id "$SKILL_ID" --tiers 1,2
abeval run --source . --skill-id "$SKILL_ID" --tiers 1 --output "$OUT/static"
```

Read `$OUT/static/run.json` and `$OUT/static/reports/scorecard.md`. The native install includes core Tier 1 checks. Install [Skillsaw and SkillSpector](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/cli.md#tier-1-scanners) on `PATH` for their additional observations or use the runner image.

### Live trials

Use the [native setup](#run-from-a-workstation), [yq v4](https://github.com/mikefarah/yq) to read YAML and [jq](https://jqlang.org/) to inspect JSON reports. Run from the catalog root in a shell with `abeval` on your path. **Live trials create temporary pods and consume model quota.** Choose your skill **before** running the plan.

| Goal | Set `SKILL_ID` to | Workload settings |
|---|---|---|
| Try two cases | `rh-sre/system-context` | rh-sre settings below |
| Run six CVE cases | `rh-sre/cve-validation` | rh-sre settings below |
| Run the tutorial | `rh-basic/red-hat-support-severity` | Keep your tutorial ID. Copy only the environment settings from the [trial configuration example](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/README.md#local-orchestration-with-remote-trials). Skip the rh-sre settings because rh-basic has no push file. |

```sh
SKILL_ID=rh-sre/system-context
OUT=$(mktemp -d)
abeval runtime check
abeval plan --source . --skill-id "$SKILL_ID" --tiers 1,2
```

Confirm the plan names your skill and both tiers.

**Workload access.** Export `ABEVAL_KUBECONFIG` with the workload kubeconfig path. Confirm the context, namespace and permissions with your operator. The cluster must be able to pull the trial image. Both your workstation and the pods need access to the model endpoints. Load `ABEVAL_LLM_API_KEY`, `ABEVAL_AGENT_API_KEY` and `ABEVAL_JUDGE_API_KEY` through your approved credential mechanism. The workload namespace also needs its own provider Secret.

**rh-sre settings.** Read the trial image, Secret name, model and endpoints from the push definition. Stop if any lookup fails.

```sh
PUSH=.tekton/rh-sre-push.yaml
export ABEVAL_NAMESPACE=agentic-plugins-evaluation
ABEVAL_TRIAL_IMAGE=$(yq -er '.spec.params[] | select(.name == "trial-image") | .value' "$PUSH")
export ABEVAL_TRIAL_IMAGE
ABEVAL_CREDENTIALS_SECRET=$(yq -er '.spec.params[] | select(.name == "workload-credentials-secret") | .value' "$PUSH")
ABEVAL_LLM_MODEL=$(yq -er '.spec.params[] | select(.name == "llm-model") | .value' "$PUSH")
ABEVAL_AGENT_BASE_URL=$(yq -er '.spec.params[] | select(.name == "agent-api-base") | .value' "$PUSH")
ABEVAL_LLM_BASE_URL=$(yq -er '.spec.params[] | select(.name == "llm-api-base") | .value' "$PUSH")
export ABEVAL_CREDENTIALS_SECRET ABEVAL_LLM_MODEL ABEVAL_AGENT_BASE_URL ABEVAL_LLM_BASE_URL
export ABEVAL_JUDGE_BASE_URL="$ABEVAL_LLM_BASE_URL"
```

**Preflight for any plugin.** Confirm the selected skill, namespace and trial image match the intended run. Add `--offline` to check only local prerequisites. Run the full check before starting trials.

```sh
printf '%s\n' "$SKILL_ID" "$ABEVAL_NAMESPACE" "$ABEVAL_TRIAL_IMAGE"
abeval doctor --source . --skill-id "$SKILL_ID" --tiers 1,2 --skill-review --submission-review on
```

After preflight succeeds, run both tiers. Use a clean checkout when recording the commit below. For uncommitted experiments omit `--revision "$(git rev-parse HEAD)"` so the report does not attribute local edits to a commit. The [score guide](tier-2-pairwise.md#interpret-the-scores) explains how to interpret the report.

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

These steps assume both build definitions are in place. For a new plugin, [register the Component and test a PR](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md) first. Check [model credentials and trial pod permissions](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/workload-setup.md) before merging. If the same push should send facts to Compass, [install the publication scenario](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/compass-publication.md) first.

1. Open a GitHub PR against `main`. The scoped PR build runs Tier 1. A change under `rh-sre/` or `submissions/rh-sre/` selects the plugin. The [event expression](../.tekton/rh-sre-pull-request.yaml) lists shared paths. Changes confined to the top-level `docs/` directory do not match. Markdown under `rh-sre/` does match.
2. Add the exact label `evaluate` **before merge** to request behavioral trials. If you lack label access, ask a maintainer. The PR build still runs Tier 1.
3. After merge, find the push build for the merged SHA. The pinned selector matches the repository, target branch and merge commit. A successful lookup without a labeled match selects Tier 1. Lookup errors fail the selector.
4. [Check the PipelineRun and evidence](evaluation-pipelines.md). Verify `EVALUATION_TIERS` equals `1,2` before interpreting the scores.

## Onboard another plugin

**Already in Compass?** [Follow the Konflux setup guide](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md) for downloadable manifests, official Konflux instructions and the first evaluation. Use this checklist to prepare the handoff. For new skills, start with the [contribution guide](../CONTRIBUTING.md#manual-contribution).

Send the tenant operator your repository URL, target branch, source directory (`.` for this layout), plugin ID, version, intended markets and skill list. Agree on who will register the Component and review the first push.

On the plugin entity, set a numeric `agentic-plugins.redhat.com/version` such as `1.0.1`. The [packaging contract](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/docs/SOURCE-CONTRACT.md) uses `agentic.redhat.com/markets` for comma-separated market names. Omitting it defaults to `redhat-only`. The `publishing.redhat.com/*` flags in rh-sre serve a different purpose. Confirm market admission separately with the managed team.

| Check | Example and owner |
|---|---|
| Source identity | [Root catalog](../catalog-info.yaml), [system](../system.yaml), [plugin Location](../rh-sre/catalog-info.yaml), [plugin entity](../rh-sre/rh-sre-plugin.yaml), [instructions](../rh-sre/AGENTS.md) and [MCP declarations](../rh-sre/mcps.json). Register referenced entities in Compass. |
| Skills | Pair each [SKILL.md](../rh-sre/skills/cve-validation/SKILL.md) with its [entity](../rh-sre/skills/cve-validation/catalog-info.yaml) and a same-named [submission](../submissions/rh-sre/cve-validation/). |
| Build | Confirm the Component’s image destination, Pipelines as Code registration, build service account, clone and registry access, CA trust, shared storage and the [content Containerfile](../containers/plugin/Containerfile). |
| Credentials | Build namespace needs Compass read access, the review/judge Secret (`api-key`) and the workload kubeconfig Secret (`kubeconfig`). The workload namespace needs provider SDK keys such as `ANTHROPIC_API_KEY`. These Secrets can have the same name in different clusters. |
| Policy | Agree on approved source, candidate repository, producer and image digests, markets and evidence checks with the managed team before enabling builds. |

For a managed tenant, use the [internal developer runbook](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md#onboard-your-plugin) to preview a new Component. For GitHub, follow the [consumer wiring checks](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md). The renderer emits GitLab settings and `-pull_request.yaml`. Keep one GitHub PR file named `-pull-request.yaml` and check its path filters. For CLI 0.8 set `evaluation_persist: ''` in the developer configuration. Check both generated invocations for `persist: ''`.

Confirm a matching PR evaluates the expected inventory at Tier 1, then [check the merge push](evaluation-pipelines.md#read-the-results-in-order). Compare the source revision, packaged IDs, candidate digest and policy feedback with the operator.

## Hand off a release

1. Find the successful **push** build for the merge SHA. Ask the tenant operator for its Snapshot, the Konflux record of the built candidate. A PR image is temporary.
2. Check the market result. For an Enterprise Contract denial, include the failing rule and Snapshot when contacting the policy owner. Use the [internal troubleshooting guide](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/docs/ec-failures.md).
3. Give the [release operator](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md#hand-off-a-release-candidate) the plugin ID and version, requested market, source URL and SHA, Snapshot name and namespace, image reference with digest and [OCI report reference](evaluation-pipelines.md#retrieve-the-reports).
4. For GitLab delivery, follow the destination merge request through review and merge. Confirm the marketplace entry and release receipt. For OCI delivery, confirm the destination tag, digest and receipt.

A report attachment records evaluation evidence. [Compass fact publication](evaluation-pipelines.md#how-do-my-facts-reach-compass) needs a separate scenario. Neither operation publishes the plugin to a marketplace.
