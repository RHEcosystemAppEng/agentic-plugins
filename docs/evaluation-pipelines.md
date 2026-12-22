# Inspect a plugin build

Start with the build for the exact commit you care about. The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml) invocations both use `plugin-component-build`. The GitHub Actions jobs with similar names have their own triggers and results.

**Without cluster or registry access**, send the tenant operator the plugin ID, PR URL and commit SHA. Ask for the PipelineRun link, selected tiers, failing Task and the relevant skill’s scorecard or behavioral report. For release, also request the [push Snapshot and image digest](native-plugin-publication.md#hand-off-a-release).

A **PipelineRun** is one execution of the build. A **TaskRun** records an individual task, such as evaluating skills, and the steps it executed. To follow a result into Compass, [start with the publication checks](#how-do-my-facts-reach-compass).

**Which image ran?** In both build files, `tools-image` prepares the package and `evidence-image` verifies the report and reads Compass. The optional publisher takes `PUBLISHER_IMAGE` from its own scenario. Both rh-sre builds and the Compass scenario template use [the same tools image](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#choose-the-plugin-tools-image) for all three settings. The evaluator and trial pods keep their own images.

## Locate the run

Use the [OpenShift CLI (`oc`)](https://github.com/openshift/oc) and [jq](https://jqlang.org/) with read access to the developer namespace. Confirm the context first. This example lists the most recent rh-sre builds and their source revisions.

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

Set `BUILD` to the PipelineRun name from the first column. Use the merge commit for a push. The PR’s plugin image uses an `on-pr-` tag and expires after five days.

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

Use a successful evaluation TaskRun, an authenticated [ORAS client](https://oras.land/docs/installation/) for downloading registry files, registry read access, `tar` and `shasum`. Keep the variables from [Locate the run](#locate-the-run) in the same shell. The following commands stop if the selector returns multiple TaskRuns. For retries, select the TaskRun for the attempt you intend to inspect.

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
  printf 'Report reference: %s\n' "$REF"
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
```

For a completed Tier 2 run, read the behavioral report too.

```sh
tar -xOzf "$ARCHIVE" "$RUN_DIR/reports/report.json" |
  jq '{summary, pairwise, trials}'
```

[Interpret rewards, preferences and uplift](tier-2-pairwise.md#interpret-the-scores) · [Compact scores and full facts](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/component-score-evidence.md)

## How do my facts reach Compass?

A **fact** is an observation about one skill, such as whether its structure passed validation. Compass SoundCheck uses facts to evaluate checks for that skill’s catalog entry.

**First check whether your plugin publishes facts.** The GitHub rh-sre example reads Compass ownership and lifecycle information during the build. It has no publication scenario or opt-in label. To enable writes, [install the Compass IntegrationTestScenario and update the push definition](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/compass-publication.md). [Konflux copies custom build labels to integration runs](https://konflux-ci.dev/docs/testing/integration/creating/). Configure the Compass label once on the push definition. The separate `evaluate` label on a PR requests behavioral trials only. A successful report upload by itself tells you nothing about Compass delivery.

For a plugin with publication enabled, follow one fact through these steps.

1. **Build the report.** The evaluator writes observations under `skill_facts` in `component-evaluation.json`. The build attaches the report archive to the candidate image in the registry. [Retrieve it](#retrieve-the-reports) to see what the evaluator recorded.
2. **Sign the reference.** Tekton Chains signs an **attestation**, a statement tying the image to its build results. It includes the archive location and digests. A digest identifies the exact bytes of a file or image.
3. **Verify the push.** The [publication PipelineRun](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/main/pipelines/compass-publication/compass-publication.yaml) selects the opted-in Component from the push Snapshot. Enterprise Contract checks the signed evidence. The publisher matches the verified attestation to the image and checks the downloaded archive against the signed results.
4. **Send facts to Compass.** The publisher combines the skill observations with verified build and catalog information. It sends one batch per skill to the matching Compass catalog entity. For example, `valid-skill-structure` comes from the report, while `catalog-registration-and-owner` uses the catalog information recorded during the build.

### Check one fact in your report

After [retrieving the archive](#retrieve-the-reports), run this in the same shell. It reads the local copy of the report, even on builds where publication is disabled.

```sh
jq --arg skill "rh-sre/system-context" '
  .image_ref as $image | .evaluations[] | select(.skill_id == $skill) |
  {image: $image, skill_id, structure: .skill_facts["valid-skill-structure"]}
' "$EVIDENCE/component-evaluation.json"
```

Check `available` before interpreting `value`. For this example, the [publisher](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/main/pipelines/compass-publication/compass-publication.yaml) sends the fact as `ai5-marketplace:default/valid-skill-structure` for the [system-context catalog entity](../rh-sre/skills/system-context/catalog-info.yaml).

### Did the publisher send my facts?

Use the **publication** PipelineRun for the same push. The earlier build’s `TEST_OUTPUT_PUBLICATION` covers the registry upload. If you lack access, ask the tenant operator for the publication run and the result below. Operators can [inspect the TaskRuns](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md#confirm-compass-publication) (internal).

| What you see | What to check next |
|---|---|
| No run, or `select-component` returns `skip` | Ask whether the scenario is installed. Check the triggering Component and the label `custom.appstudio.openshift.io/compass-publish=true` on the publication run. |
| `verify-enterprise-contract` fails | Read the failed rule in the verification report. Check the Snapshot image digest and approved producer. |
| `publish-compass` fails | Check the Task logs for a signature or archive mismatch, registry access errors or a rejected Compass request. |
| `COMPASS_PUBLICATION` contains `facts_published` | This counts facts submitted across skills. For a particular score, check the skill entity, fact ID and image reference in Compass. A count alone cannot tell you whether a SoundCheck rule passed. |

If a behavioral value is missing, check `EVALUATION_TIERS` and the fact’s `available` field. Tier 1 alone produces no behavioral measurement. See [the score and fact reference](https://github.com/RHEcosystemAppEng/agentic_eval_flow/blob/skill-evaluator/Docs/component-score-evidence.md) and the [internal publication architecture](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/docs/ARCHITECTURE.md#how-facts-reach-compass).

## Check the selector bundle

The [PR](../.tekton/rh-sre-pull-request.yaml) and [push](../.tekton/rh-sre-push.yaml)
PipelineRuns pin the same [check-pr-label 0.4.2 Task](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/286a9d8f2b490841da9f75e8f3a2d4b19e7e5bde/task/check-pr-label/check-pr-label.yaml).
Konflux built this bundle from the catalog’s `main` branch after
[PR #40](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/pull/40) merged.
The tag identifies the merge commit and the digest fixes the bundle contents.

| Event | Tier selection |
|---|---|
| Pull request | `tiers: '1'` skips label lookup. |
| Push to `main` | `tiers: auto` checks the merged GitHub PR for the exact repository, branch and commit. Apply `evaluate` before merging to request `1,2`. A successful lookup without a labeled match selects `1`. An API failure fails the Task. |

From the repository root, compare the pins and inspect the published Task with
[yq v4](https://github.com/mikefarah/yq) and [the Tekton CLI (`tkn`)](https://github.com/tektoncd/cli). Expect version `0.4.2` and results `has-label`,
`should-evaluate` and `tiers`.

```sh
(
  set -eu
  selector_pin() {
    yq -er '.spec.params[] | select(.name == "label-task-bundle") | .value' "$1"
  }
  PR_PIN=$(selector_pin .tekton/rh-sre-pull-request.yaml)
  PUSH_PIN=$(selector_pin .tekton/rh-sre-push.yaml)
  printf 'PR    %s\nPush  %s\n' "$PR_PIN" "$PUSH_PIN"
  test "$PR_PIN" = "$PUSH_PIN"
  TASK=$(tkn bundle list "$PR_PIN" task check-pr-label -o yaml)
  printf '%s\n' "$TASK" | yq -er '.metadata.labels["app.kubernetes.io/version"], .spec.results[].name'
)
```

The Pipeline maps `git-url` to the Task’s `source-url` and consumes `tiers`.
For mirrored builds, `mirror-source` selects the upstream repository exclusively.
Passing `git-url` or `target-label` directly to the Task selects the generic
`has-label` interface, which leaves `tiers` unset.

For upgrades, [verify the published bundle](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/build-and-update.md#3-publish-one-reviewed-task-and-verify-its-digest)
and confirm the exact tag and digest in the release policy’s `trusted_tasks`.
Update both pins together and check `EVALUATION_TIERS` on the next build.

## Troubleshoot by symptom

| Symptom | Next check |
|---|---|
| No PipelineRun | Check the event, `main` target, watched paths and Pipelines as Code registration. Only relevant changes trigger the build. |
| Missing Tier 2 | Check the merged SHA, `evaluate` label and `select-evaluation-tiers` logs. The pinned GitHub lookup can use `github-pr-read-token`, key `token`. An API failure differs from a successful lookup with no match. |
| Trial pod fails to start | Check workload namespace events, service account access, registry permissions and the pinned trial image. Inspect the runner version if skill upload tries to create `/runtime/skills`. |
| Model call returns 403 | Check provider authorization for the effective model in both clusters. Review credentials, trial provider keys and endpoint paths can differ. |
| Green build with zero behavior | Read the workflow checks in each arm. A preferred report can fail a required tool-call check. Review `minimum_reward` and warning versus blocking modes. |
| Missing report or facts | Inspect `package-oci-reports`, `attach-oci-reports` and `emit-results`. A missing score is unavailable evidence. Never replace it with a zero or an older build’s result. |
| Compass has no new facts | [Trace the fact from report to publication](#how-do-my-facts-reach-compass). Check the publication run for the same push. |
| Market denied | Give the policy owner the Snapshot, image digest, source SHA and EC rule message. See the [internal runbook](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md). |
