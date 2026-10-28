---
title: Skill evaluation pipelines
category: references
tags: [ci, konflux, evaluation]
last_updated: 2026-10-28
---

# Skill evaluation pipelines

The [PR pipeline](../.tekton/skills-evaluation-pull-request.yaml) and
[push pipeline](../.tekton/skills-evaluation-push.yaml) call `aeh-skill-eval:2.1.1`
once with the discovered changed-skills array. The installed CLI 0.5.0 evaluates
those skills in sequence through the existing single-skill workflow. There is no
Matrix or per-skill task fanout. Separate pipeline runs remain allowed in parallel.
The CLI owns validation, scans, reviews, trial execution, reports, application
persistence, and timeout-only retries. Konflux owns trusted artifacts, image
builds, OCI attachment, result exposure, and eligible SHA registration.

| Default | Pull request | Push to main |
|---|---|---|
| `tiers` | `1` | `auto`: `1,2` when the merged MR has the `evaluate` label; otherwise `1` |
| `n-concurrent` | `2` | `2` |
| `persist` | Empty | `postgres,s3` |
| Skill LLM review | Disabled | Disabled unless `skill-review=true` |
| OCI report attachment | Disabled | Attach reports to the built component image |
| SHA registration | Disabled | After static/publication gates pass, when Tier 2 was selected |

Changed-skill discovery compares catalog registration SHAs against the evaluated
revision. Discovery and label checking run alongside the component image build.
Push evaluation waits for the built image digest so report evidence can attach
to it. PR evaluation runs independently of the component build.

## Select tiers and persistence

Set PipelineRun parameters under `spec.params`; every supported parameter is
listed in the embedded `pipelineSpec.params` of each pipeline YAML.

```yaml
- name: tiers
  value: "1,2"
- name: persist
  value: postgres,s3
- name: persistence-required
  value: "true"
```

Explicit `tiers=1`, `2`, or `1,2` overrides label-based selection. `auto` is
supported only by the push pipeline; the selector resolves it before calling the
CLI task. Tier 1 runs structure, security, and quality checks. Tier 2 validates
an AEH submission, applies its review policy, and runs remote Harbor trials.
Combined tiers execute sequentially. Blocking Tier 1 findings stop Tier 2 unless
`continue-on-tier1-failure=true`.

Every changed skill selected for Tier 2 must have a valid submission under
`submissions/<pack>/<skill>`. Missing submissions produce ERROR; the CLI does not
silently downgrade the request to Tier 1. Cases, control/treatment configuration,
models, mock MCP fixtures, review policy, and thresholds belong to the submission.
Trials register fixture-backed stdio MCP servers only.

`persist` accepts `postgres`, `s3`, and `compass`, separated by commas. Empty
means no application publication. Credentials alone do not enable a destination.
Selected destinations are required by default; set `persistence-required=false`
to make their failures advisory. OCI attachment is a separate Konflux operation
and remains required on pushes.

Compass is explicit because each selected skill must configure
`gate_policy.push_facts` in its submission metadata. Set
`persist=postgres,s3,compass` when the selected skills have that configuration.
Skills without it cannot satisfy a requested Compass destination.

## Runtime and credential parameters

| Parameters | Configuration |
|---|---|
| `evaluation-image`, `trial-image`, `n-concurrent` | Digest-pinned `v1.0.3-runner` (CLI 0.5.0) and `v1.0.2-trial`; two AEH trial cases may run concurrently per skill. The pipeline maps `trial-image` to the task's `aeh-image`. |
| `llm-api-base`, `llm-model`, `llm-secret` | Review and suite-level judge settings. The LiteLLM OpenAI-compatible URL ends in `/v1`; the Secret supplies `api-key`. |
| `agent-api-base` | Claude's Anthropic-compatible LiteLLM gateway root, without `/v1`. |
| `skill-review`, `submission-review` | Optional skill review and submission review selection (`auto`, `on`, `off`). |
| `aeh-model-override`, `aeh-judge-model-override` | Override submission agent/judge models. |
| `aeh-kubeconfig-secret`, `workload-namespace` | Workload access; the Konflux Secret contains `kubeconfig`. |
| `workload-credentials-secret`, `workload-service-account` | Existing workload model Secret and optional trial service account. |
| `database-secret` | `database-url` and optional `database-tls-route-host`. |
| `s3-secret`, `s3-bucket` | S3 endpoint/access settings and report bucket. Secret keys: `endpoint-url`, `root-user`, `root-password`; optional `insecure-skip-tls-verify`. |
| `compass-secret` | `token` for explicitly selected Compass publication. |
| `ca-bundle-configmap` | Trusted runner CA bundle under `ca-bundle.crt`. |
| `otel-exporter-endpoint` | Optional OTLP/gRPC tracing. |

The workload Secret must already exist in the workload namespace with native SDK
keys such as `ANTHROPIC_API_KEY` and `OPENAI_API_KEY`. A controller Secret containing
only `api-key` does not populate pod credentials. Trial images and provider
endpoints must be reachable from the workload cluster. Private CA roots must be
trusted by both controller clients and the trial SDKs using them.

Runtime versions come from the selected images. There are no scanner-version,
runner-selection, plaintext API-key, or evaluation-config filename parameters.
The previous uppercase evaluation parameters are replaced by the names above.

CLI 0.5.0 requires a fresh PostgreSQL evidence schema v2 database when `postgres`
is selected; the old schema is not migrated or deleted. Results include each
skill's plugin, source commit, built component image when available, arm and
judge scores, pairwise outcomes, finding severities, and uploaded S3 report links.
Plugin queries derive their summaries from the latest evaluation of each skill.
S3 report keys use `<plugin>/<skill>/<run-id>/`; publication outcomes remain in
`run.json`.

## Results and registration

The evaluation task emits bounded aggregate `TEST_OUTPUT_TIER_A`,
`TEST_OUTPUT_TIER_B`, and `TEST_OUTPUT_PUBLICATION` results. Pipeline result
aliases `TEST_OUTPUT`, `TEST_OUTPUT_TIER_B_AGGREGATE`, and
`TEST_OUTPUT_PUBLICATION_AGGREGATE` keep their existing meanings. The old
per-skill array results are replaced by aggregate strings; detailed outcomes
live in the batch manifest and per-skill report files.

The task emits all results before failing static or required-publication gates.
Tier 2 remains informational. Unrequested tiers are excluded and empty discovery
succeeds without launching trials. Missing, incomplete, or mismatched evidence
fails closed. One OCI archive contains batch.json and all available per-skill
run.json and reports; the configured plugin skills trees and fixtures are unchanged.

`command-timeout` defaults to 7200 seconds per external command.
`timeout-retries` defaults to one additional attempt (0–5 supported), only for
AEH arm command/native trial timeouts. Completed verdict failures and publication
failures do not trigger a trial rerun. Retry stops the local process group and
awaits deletion of only the recorded invocation's workload pods. Unconfirmed
cleanup prevents later trials. Control is retained when treatment is retried;
scans, reviews, report generation, and persistence run once per skill.

PipelineRuns have a 24-hour overall budget, a 23-hour tasks budget, and a
22-hour evaluation task cap. Tune these for the changed-skill count and bounded
retry budget; do not enable whole-batch Tekton retries. The existing evidence
PVC holds isolated child run directories and summary.json.

Push registration uses `update-registered-shas:1.0.0` and waits for the gated
evaluation task. It reads the revision-bound summary from the shared evidence
workspace, validates the exact expected skill set, and correlates outcomes by ID.
Completed trial FAILURE/WARNING verdicts remain registerable. Runtime ERROR,
unexecuted, missing, and invalid outcomes leave affected skills at their previous
SHA. Only the explicit eligible set is updated. Registration runs only when
Tier 2 was selected. PRs never register or push catalog revisions.

The bot uses `[skip-evaluation]` to prevent recursive evaluation. The push
pipeline also recognizes historical `[skip-fanout]` bookkeeping commits.

## Validate changes locally

```sh
uv run --group dev pytest scripts/test_evaluation_pipelines.py -q
```

Tests check the released task interfaces, bundle pins, result references, sequential batch
wiring, tier selection, and revision-bound registration handling. Interface snapshots live in
`scripts/fixtures/evaluation-task-contracts.json`; refresh them from the released
bundle definitions when upgrading task interfaces. These tests do not access a
cluster, call models, build images, publish artifacts, or push commits.
