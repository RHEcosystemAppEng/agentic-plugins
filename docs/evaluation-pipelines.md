# Inspect a plugin build

Start with the build for the exact commit you care about. The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml) invocations both use `plugin-component-build`. The GitHub Actions jobs with similar names have their own triggers and results.

## Locate the run

Use `oc` and `jq` with read access to the developer namespace. Confirm the context first. This example lists the most recent rh-sre builds and their source revisions.

```sh
KONFLUX_CONTEXT=$(oc config current-context)
DEV_NS=skills-marketplace-tenant
PLUGIN=rh-sre
oc --context="$KONFLUX_CONTEXT" -n "$DEV_NS" get pipelineruns \
  -l "appstudio.openshift.io/component=$PLUGIN" -o json |
  jq -r '.items | sort_by(.metadata.creationTimestamp) | reverse | .[:10][] |
    [.metadata.name, .metadata.creationTimestamp,
     .metadata.annotations["build.appstudio.redhat.com/commit_sha"],
     .status.conditions[0].reason] | @tsv'
```

Set `BUILD` to the PipelineRun name from the first column. Use the merge commit for a push. The PR candidate uses an `on-pr-` tag and expires after five days.

```sh
oc --context="$KONFLUX_CONTEXT" -n "$DEV_NS" get pipelinerun "$BUILD" -o json |
  jq '{conditions:.status.conditions, results:.status.results}'
oc --context="$KONFLUX_CONTEXT" -n "$DEV_NS" get taskruns \
  -l "tekton.dev/pipelineRun=$BUILD" -L tekton.dev/pipelineTask
```

## Read the results in order

| Question | Where to look |
|---|---|
| Did I select the right candidate? | Compare Pipeline results `CHAINS-GIT_COMMIT`, `IMAGE_URL` and `IMAGE_DIGEST` with the source and Snapshot. |
| Which tiers ran? | `EVALUATION_TIERS` resolves to `1` for the PR. A push uses `auto` and the [pinned selector](#check-the-selector-bundle) to choose `1` or `1,2`. |
| Which skills were included? | `prepare-plugin` emits the manifest in `SCRIPT_OUTPUT` and all packaged IDs in `SCRIPT_OUTPUT_ARRAY`. The evaluation Task parameter `changed-skills` receives the whole array. |
| Did the checks pass? | `TEST_OUTPUT` follows `TEST_OUTPUT_TIER_A`. Read `TEST_OUTPUT_TIER_B` separately. An unrequested Tier 2 shows `SKIPPED`. Inspect each skill’s steps and case errors before relying on the verdict. |
| Were reports attached? | `TEST_OUTPUT_PUBLICATION` covers OCI attachment here. The `evaluate-skill` TaskRun contains `PLUGIN_EVALUATION` and `skill-reports-ARTIFACT_OUTPUTS`. |
| What was verified? | `verify-plugin-evidence` emits `PLUGIN_VERIFICATION`. `collect-plugin-context` reads Compass and emits `COMPASS_CONTEXT`. Chains records build results in signed provenance. Enterprise Contract (EC) checks the Snapshot against policy. |

## Retrieve the reports

Use a successful evaluation TaskRun, an authenticated ORAS client and registry read access. The following commands stop if the selector returns multiple TaskRuns. For retries, select the TaskRun for the attempt you intend to inspect.

```sh
EVIDENCE=$(mktemp -d)
oc --context="$KONFLUX_CONTEXT" -n "$DEV_NS" get taskruns \
  -l "tekton.dev/pipelineRun=$BUILD,tekton.dev/pipelineTask=evaluate-skill" -o json \
  > "$EVIDENCE/tasks.json"
jq -e '.items | if length == 1 then .[0].status.results else error("select one TaskRun") end |
  map(select(.name == "PLUGIN_EVALUATION" or .name == "skill-reports-ARTIFACT_OUTPUTS") |
      {key:.name, value:(.value | if type=="string" then fromjson else . end)}) |
  from_entries' "$EVIDENCE/tasks.json" > "$EVIDENCE/results.json"
jq '.PLUGIN_EVALUATION | {plugin_id, source_revision, image_ref, tiers, skill_count,
    score_contract, score_columns, skill_scores, evidence_digest}' "$EVIDENCE/results.json"
```

Three digests serve different purposes. `IMAGE_DIGEST` identifies the built plugin. The attachment digest locates its OCI reports. `evidence_digest` is the SHA-256 of the exact `component-evaluation.json` bytes. Compare it before interpreting the file. This consistency check does not verify the attestation signature.

```sh
(
  set -eu
  cd "$EVIDENCE"
  REF=$(jq -er '.["skill-reports-ARTIFACT_OUTPUTS"] |
    select((.uri | length) > 0 and (.digest | startswith("sha256:"))) |
    (.uri | sub(":[^/:]+$"; "")) + "@" + .digest' results.json)
  oras pull "$REF" -o archive
  tar -tzf archive/reports.tar.gz
  tar -xOzf archive/reports.tar.gz component-evaluation.json > component-evaluation.json
  EXPECTED=$(jq -er '.PLUGIN_EVALUATION.evidence_digest' results.json)
  test "$EXPECTED" = "sha256:$(shasum -a 256 component-evaluation.json | awk '{print $1}')"
  jq '.evaluations[] | {skill_id, metrics, uplift:.skill_facts["pairwise-performance-uplift"]}' component-evaluation.json
)
```

To inspect one skill without unpacking the whole archive, find its directory in `batch.json`. For Tier 1 only, inspect `run.json` and `reports/scorecard.json`. The behavioral report requires a completed evaluation.

```sh
ARCHIVE="$EVIDENCE/archive/reports.tar.gz"
SKILL_ID=rh-sre/cve-validation
RUN_DIR=$(tar -xOzf "$ARCHIVE" batch.json | jq -er --arg id "$SKILL_ID" '.items[] | select(.skill_id==$id) | .run_dir')
tar -xOzf "$ARCHIVE" "$RUN_DIR/run.json" | jq '.steps[] | {name,status,verdict,blocking,reason}'
tar -xOzf "$ARCHIVE" "$RUN_DIR/reports/report.json" |
  jq '{summary, pairwise, trials}'
```

[Interpret rewards, preferences and uplift](tier-2-pairwise.md#interpret-the-scores) · [Compact scores and full facts](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/component-score-evidence.md)

## Check the selector bundle

The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml)
definitions pass `label-task-bundle` to the same Pipeline. Inspect both from
the plugin root with Mike Farah’s `yq` v4.

```sh
for file in .tekton/rh-sre-pull-request.yaml .tekton/rh-sre-push.yaml; do
  echo "$file"
  yq -er '.spec.params[] | select(.name == "label-task-bundle") | .value' "$file"
done
```

The [0.3.0 selector](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/8a8d5ac9df34a006004189dea3158cd9a9a73559/task/check-pr-label/check-pr-label.yaml)
and [0.4.1 Task](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/480108e80a760c86a7ef6734c50dd4eaf4201063/task/check-pr-label/check-pr-label.yaml)
both accept the plugin inputs and return `tiers`. Version 0.4.1 also supports
a generic `has-label` result. The Pipeline maps its `git-url` to the Task's
`source-url`. Passing `git-url` or `target-label` to the Task directly would
select the generic interface and leave the plugin without its tier result.

For a temporary bundle test, confirm the exact reference with the policy
owner. Change only `label-task-bundle` in the PR file. This exercises explicit
Tier 1. Test `auto` separately with a known merged revision. Before merging,
restore the approved reference or use the approved post-merge bundle in both
files. Keep `on-pr-` bundles out of merged definitions. A successful PR
build alone does not exercise the merged-label lookup.

## Troubleshoot by symptom

| Symptom | Next check |
|---|---|
| No PipelineRun | Check the event, `main` target, watched paths and Pipelines as Code registration. Only relevant changes trigger the build. |
| Missing Tier 2 | Check the merged SHA, `evaluate` label and `select-evaluation-tiers` logs. The pinned GitHub lookup can use `github-pr-read-token`, key `token`. An API failure differs from a successful lookup with no match. |
| Trial pod fails to start | Check workload namespace events, service account access, registry permissions and the pinned trial image. Inspect the runner version if skill upload tries to create `/runtime/skills`. |
| Model call returns 403 | Check provider authorization for the effective model in both clusters. Review credentials, trial provider keys and endpoint paths can differ. |
| Green build with zero behavior | Read the workflow checks in each arm. A preferred report can fail a required tool-call check. Review `minimum_reward` and warning versus blocking modes. |
| Missing report or facts | Inspect `package-oci-reports`, `attach-oci-reports` and `emit-results`. A missing score is unavailable evidence. Never replace it with a zero or an older build’s result. |
| Compass has no new facts | The build only reads context. Check whether the separate [publisher](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/main/pipelines/compass-publication/compass-publication.yaml) is installed and its selection labels are present. This checkout defines no publication scenario and sets no `compass-publish` label. |
| Market denied | Give the policy owner the Snapshot, image digest, source SHA and EC rule message. See the [internal runbook](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md). |
