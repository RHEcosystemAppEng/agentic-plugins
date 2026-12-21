# Evaluate a plugin in Konflux

Start with `rh-sre`. It has a working example of each file you need, from the skill instructions to the PipelineRun. A matching change builds one plugin and evaluates **every packaged skill** in that plugin.

| I want to… | Start here |
|---|---|
| Check a change before opening a PR | [Validate the plugin locally](native-plugin-publication.md#validate-the-inventory) |
| Write my first behavioral test | [Build a pairwise submission](tier-2-pairwise.md) |
| Get behavioral results after merge | [Request Tier 2](native-plugin-publication.md#request-tier-2) |
| Understand a pass, failure or missing score | [Inspect the build](evaluation-pipelines.md) · [Compare the metrics](tier-2-pairwise.md#interpret-the-scores) |
| Onboard another plugin | [Prepare a Component](native-plugin-publication.md#onboard-another-plugin) |
| Investigate market approval or delivery | [Managed operator runbook](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/blob/per-plugin-componnent/RUNBOOK.md) (internal) |

## The path from PR to evidence

```mermaid
flowchart TD
  PR["PR targeting main"] --> T1["Tier 1"]
  Push["Push to main"] --> Label{"Matching merged PR<br/>labeled evaluate?"}
  Label -->|No| T1
  Label -->|Yes| T2["Tier 1 and Tier 2"]
  T1 --> Batch["One batch for the plugin inventory"]
  T2 --> Batch
  Batch --> Image["Candidate image and OCI report archive"]
  Image --> Check["Verify evidence and collect Compass context"]
  Check --> Signed["Chains provenance and Snapshot checks"]
  Signed --> Policy["Enterprise Contract feedback"]
  Signed -.-> Optional["Optional publication scenario<br/>verify evidence before writing facts"]
```

The diagram shows a successful label lookup. An API error stops selection. Open the [detailed HTML diagram](evaluation-pipeline-diagram/flow.html) locally for expandable stage notes. GitHub displays the HTML source.

## Where to make a change

| Responsibility | Source of truth |
|---|---|
| Skill, case, model and build inputs | This GitHub repository. [PR build](../.tekton/rh-sre-pull-request.yaml) and [push build](../.tekton/rh-sre-push.yaml) target `main`. |
| CLI, scanners, trial environment and scoring | [agentic_eval_flow · skill-evaluator](https://github.com/RHEcosystemAppEng/agentic_eval_flow/tree/skill-evaluator) |
| Reusable Pipeline, Tasks and publisher | [konflux-ai5-evaluation · main](https://github.com/RHEcosystemAppEng/konflux-ai5-evaluation/tree/main) |
| Packaging, tenant configuration, policy and release | [plugin-pipeline · per-plugin-componnent](https://gitlab.cee.redhat.com/ai5-marketplace/plugin-pipeline/-/tree/per-plugin-componnent) (internal GitLab) |

A repository branch shows current development. For an actual build, use the image and bundle digests from the PipelineRun at its source revision. The plugin build uses the selector’s `tiers` result. [Check the selector and its bundle](evaluation-pipelines.md#check-the-selector-bundle) before changing either PipelineRun.
