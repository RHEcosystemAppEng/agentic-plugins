# Develop, test and publish a plugin

Start in this repository. **rh-sre** is the only plugin here with both Konflux build definitions. Its example lives on `konflux-p02`. The builds watch changes targeting `main`. A matching change evaluates every packaged skill in that plugin.

## Already have a plugin in Compass?

[**Start the Konflux walkthrough**](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md) if you have no Component yet. You can write and validate [behavioral submissions](tier-2-pairwise.md) while your tenant operator sets up access.

1. [Create or reuse an Application and register your Component](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#0-create-the-application-and-component). Connect [Pipelines as Code](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#1-connect-pipelines-as-code) so Git events start builds. When copying the rh-sre files, [check that your tenant approves the shared plugin tools image](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#choose-the-plugin-tools-image) in both builds.
2. [Check build access](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#2-prepare-build-access) and [test Tier 1 on a PR](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#3-test-tier-1-on-a-pull-request).
3. [Configure EnMaaS or another model provider and OpenShift trial pods](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/workload-setup.md). The checklist separates build Secrets from workload Secrets.
4. To send results to Compass, [install the optional IntegrationTestScenario](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/compass-publication.md) and set `custom.appstudio.openshift.io/compass-publish: 'true'` once in the push PipelineRun’s `metadata.labels`. The GitLab renderer adds it when `post_build_compass: true` is set.
5. [Add `evaluate` to the PR and merge](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/blob/d557aa69710c0bfe1775566d5333ab481355f8b3/docs/onboarding.md#5-request-a-full-evaluation). Check the push ran both tiers, then [verify your skill’s facts](evaluation-pipelines.md#how-do-my-facts-reach-compass).

## First time here?

Follow [system-context](../rh-sre/skills/system-context/SKILL.md) from the user request to the grade. Read [one input](../submissions/rh-sre/system-context/cases/case-001/input.yaml), then the [grader’s expected evidence](../submissions/rh-sre/system-context/cases/case-001/annotations.yaml). Run the [local checks](native-plugin-publication.md#validate-the-inventory) before spending model quota. You can do this without cluster access.

| I want to… | Start here | What to look for |
|---|---|---|
| Add or import a skill | [Contribution guide](../CONTRIBUTING.md) | Skill instructions, routing, catalog entity and a matching submission for behavioral tests |
| Change existing behavior | [Add a case](tier-2-pairwise.md#2-write-one-user-request-and-its-grading-evidence) · [Mock tools](tier-2-pairwise.md#4-add-mock-tools-when-needed) | A regression case with the same inputs for both arms |
| Write a first test without tools | [Pairwise tutorial](tier-2-pairwise.md) | A local rh-basic example you can validate in both modes |
| Run one skill | [Local CLI](native-plugin-publication.md#run-from-a-workstation) · [Live trials](native-plugin-publication.md#live-trials) · [Models](native-plugin-publication.md#choose-the-model) | A local scorecard and, after live trials, a behavioral report |
| Get results after merge | [Request Tier 2](native-plugin-publication.md#request-tier-2) | The push for the merge commit reports `EVALUATION_TIERS=1,2` |
| Understand a result | [Find the report](evaluation-pipelines.md) · [Compare scores](tier-2-pairwise.md#interpret-the-scores) · [Troubleshoot](evaluation-pipelines.md#troubleshoot-by-symptom) | Check the revision, case coverage and errors before comparing scores |
| Find my results in Compass | [How do my facts reach Compass?](evaluation-pipelines.md#how-do-my-facts-reach-compass) | The separate publisher reports how many facts it submitted for the push |
| Onboard another plugin | [Start with an existing plugin](#already-have-a-plugin-in-compass) | From Component registration through the first evaluated push |
| Resolve a denial or publish | [Release handoff](native-plugin-publication.md#hand-off-a-release) · [Policy failures](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/docs/ec-failures.md) (internal) | An approved push candidate and confirmation from the destination |

## Which checks ran?

| Check | Tier 1 | Tier 2 |
|---|---|---|
| GitHub Actions | Skill format | Skill design |
| Konflux | Static checks across the packaged inventory | Behavioral trials on the workload cluster |

## The path from PR to evidence

Konflux tracks each plugin as a **Component**. A **Snapshot** records which source revision and image were built. An **attestation** is a signed statement about that image and the checks that ran.

```mermaid
flowchart TD
  PR["Matching PR targeting main"] --> T1["Tier 1"]
  Push["Matching push to main"] --> Label{"Merged PR labeled evaluate?"}
  Label -->|No| T1
  Label -->|Yes| T2["Tier 1 and Tier 2"]
  T1 --> Build["Package the inventory and build the candidate image"]
  T2 --> Build
  Build --> Batch["Evaluate every packaged skill and attach OCI reports"]
  Batch --> Check["Verify evidence and read Compass context"]
  Check --> Signed["Sign provenance and create a Snapshot"]
  Signed --> Policy["Enterprise Contract feedback"]
  Policy -->|Approved push| Handoff["Hand off the Snapshot for release review"]
  Signed -.->|Opted-in push| Verify["Verify the attestation and matching report"]
  Verify --> Compass["Submit per-skill facts to Compass SoundCheck"]
```

The GitHub rh-sre example reads Compass during the build. It does not enable the [optional publication step](evaluation-pipelines.md#how-do-my-facts-reach-compass). The `evaluate` label requests trials only.

The diagram shows a successful label lookup. An API error stops selection. Open the [detailed HTML diagram](evaluation-pipeline-diagram/flow.html) locally for expandable stage notes. GitHub displays the HTML source.

## Where to make a change

| Responsibility | Source of truth |
|---|---|
| Skill, case, model and build inputs | This GitHub repository. [PR build](../.tekton/rh-sre-pull-request.yaml) and [push build](../.tekton/rh-sre-push.yaml) target `main`. |
| CLI, scanners, trial environment and scoring | [agentic_eval_flow · skill-evaluator](https://github.com/RHEcosystemAppEng/agentic_eval_flow/tree/skill-evaluator) |
| Reusable Pipeline, Tasks and publisher | [konflux-ai5-evaluation · main](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/tree/main) |
| Packaging, tenant configuration, policy and release | [plugin-pipeline · per-plugin-componnent](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/tree/per-plugin-componnent) (internal GitLab) |

A repository branch shows current development. For an actual build, use the image and bundle digests from the PipelineRun at its source revision. The plugin build uses the selector’s `tiers` result. [Check the selector and its bundle](evaluation-pipelines.md#check-the-selector-bundle) before changing either PipelineRun.
