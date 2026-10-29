"""Pipeline compatibility with released bundles and explicit evaluation selection."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from register_evaluation_results import eligible_skills

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = json.loads((ROOT / "scripts/fixtures/evaluation-task-contracts.json").read_text())
PIPELINES = [ROOT / f".tekton/skills-evaluation-{event}.yaml" for event in ("pull-request", "push")]


def parameters(items):
    return {item["name"]: item["value"] for item in items}


@pytest.fixture(params=PIPELINES, ids=["pull-request", "push"])
def pipeline(request):
    return yaml.safe_load(request.param.read_text())["spec"]["pipelineSpec"]


def task_map(pipeline):
    return {task["name"]: task for task in pipeline["tasks"]}


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for child in value.values():
            yield from strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from strings(child)


def test_pipeline_calls_match_released_task_interfaces(pipeline):
    for task in pipeline["tasks"]:
        ref = task.get("taskRef", {})
        if ref.get("resolver") != "bundles":
            continue
        reference = parameters(ref["params"])
        if reference["name"] not in CONTRACTS:
            continue
        contract = CONTRACTS[reference["name"]]
        assert reference["bundle"] == contract["bundle"]
        assert reference["kind"] == "task"
        supplied = parameters(task.get("params", []))
        for item in task.get("matrix", {}).get("params", []):
            assert item["name"] not in supplied
            supplied[item["name"]] = item["value"]
        assert supplied.keys() <= contract["params"].keys()
        assert set(contract["required"]) <= supplied.keys()
        assert {w["name"] for w in task.get("workspaces", [])} == set(contract["workspaces"])


def test_pipeline_references_and_dependencies_resolve(pipeline):
    tasks = task_map(pipeline)
    names = {p["name"] for p in pipeline["params"]}
    workspaces = {w["name"] for w in pipeline["workspaces"]}
    ancestors = {}

    def dependencies(name, active=()):
        assert name not in active, "Pipeline dependency cycle"
        if name in ancestors:
            return ancestors[name]
        task = tasks[name]
        refs = set(task.get("runAfter", []))
        for value in strings({k: v for k, v in task.items() if k != "taskSpec"}):
            refs.update(re.findall(r"\$\(tasks\.([\w-]+)\.", value))
        assert refs <= tasks.keys()
        result = set(refs)
        for ref in refs:
            result |= dependencies(ref, (*active, name))
        ancestors[name] = result
        return result

    for name, task in tasks.items():
        dependencies(name)
        for value in strings({k: v for k, v in task.items() if k != "taskSpec"}):
            assert set(re.findall(r"\$\(params\.([\w-]+)", value)) <= names
        assert {w["workspace"] for w in task.get("workspaces", [])} <= workspaces
    for value in strings(pipeline):
        for name, result in re.findall(r"\$\(tasks\.([\w-]+)\.results\.([\w-]+)", value):
            assert name in tasks
            task = tasks[name]
            if "taskSpec" in task:
                available = {r["name"] for r in task["taskSpec"].get("results", [])}
            else:
                reference = parameters(task["taskRef"]["params"])
                if reference["name"] not in CONTRACTS:
                    continue
                available = set(CONTRACTS[reference["name"]]["results"])
            assert result in available


def test_evaluation_uses_explicit_tiers_and_secret_backed_credentials(pipeline):
    tasks = task_map(pipeline)
    params = {p["name"]: p for p in pipeline["params"]}
    values = parameters(tasks["evaluate-skill"]["params"])
    assert values["persist"] == "$(params.persist)"
    assert values["llm-secret"] == "$(params.llm-secret)"
    assert values["llm-api-base"] == "$(params.llm-api-base)"
    assert values["agent-api-base"] == "$(params.agent-api-base)"
    assert params["llm-api-base"]["default"].endswith("/v1")
    assert params["agent-api-base"]["default"] == params["llm-api-base"]["default"].removesuffix("/v1")
    assert params["skill-review"]["default"] == "false"
    assert params["insecure-ssl"]["default"] == "true"
    assert values["insecure-ssl"] == "$(params.insecure-ssl)"
    assert params["evaluation-image"]["default"] == CONTRACTS["aeh-skill-eval"]["images"]["evaluation-image"]
    assert params["n-concurrent"]["default"] == "2"
    assert values["n-concurrent"] == "$(params.n-concurrent)"
    assert params["trial-image"]["default"] == CONTRACTS["aeh-skill-eval"]["images"]["aeh-image"]
    assert values["evaluation-image"] == "$(params.evaluation-image)"
    assert values["aeh-image"] == "$(params.trial-image)"
    assert not any("api-key" in name.lower().replace("_", "-") for name in params)
    assert tasks["discover-changed-skills"]["runAfter"] == ["clone-repository"]
    assert values["source-artifact"] == "$(tasks.clone-repository.results.SOURCE_ARTIFACT)"
    assert values["changed-skills"] == "$(tasks.discover-changed-skills.results.changed-skills[*])"
    assert not any("matrix" in task for task in tasks.values())
    assert values["timeout-retries"] == "$(params.timeout-retries)"
    assert values["command-timeout"] == "$(params.command-timeout)"
    if "check-pr-label" in tasks:
        assert params["tiers"]["default"] == "auto"
        assert params["persist"]["default"] == "postgres,s3"
        assert values["tiers"] == "$(tasks.select-evaluation-tiers.results.tiers)"
        assert values["image-url"] == "$(tasks.build-image-index.results.IMAGE_URL)"
        assert values["image-digest"] == "$(tasks.build-image-index.results.IMAGE_DIGEST)"
        assert "build-image-index" in tasks["evaluate-skill"]["runAfter"]
    else:
        assert params["tiers"]["default"] == "1"
        assert params["persist"]["default"] == ""
        assert values["tiers"] == "$(params.tiers)"
        assert "image-url" not in values and "image-digest" not in values
        assert "update-registered-shas" not in tasks
        assert "build-image-index" not in tasks["evaluate-skill"]["runAfter"]


def test_batch_results_are_aggregated_without_fanout_tasks(pipeline):
    tasks = task_map(pipeline)
    assert not {"gate-tier-a-results", "emit-eval-result", "gate-publication-results"} & tasks.keys()
    assert not any("aggregate-fanout-result" in value for value in strings(pipeline))
    results = {item["name"]: item for item in pipeline["results"]}
    for name in ("TEST_OUTPUT_TIER_A", "TEST_OUTPUT_TIER_B", "TEST_OUTPUT_PUBLICATION"):
        assert results[name]["type"] == "string"
        assert results[name]["value"] == f"$(tasks.evaluate-skill.results.{name})"


def test_push_registration_waits_for_batch_gates_and_reads_its_manifest():
    push = yaml.safe_load(PIPELINES[1].read_text())
    tasks = task_map(push["spec"]["pipelineSpec"])
    register = tasks["update-registered-shas"]
    assert register["runAfter"] == ["evaluate-skill"]
    assert (
        parameters(register["params"])["should-evaluate"] == "$(tasks.select-evaluation-tiers.results.should-register)"
    )
    assert parameters(register["params"])["batch-manifest"] == "$(tasks.evaluate-skill.results.batch-manifest)"
    assert {w["name"]: w["workspace"] for w in register["workspaces"]}["source"] == "shared-workspace"
    assert "[skip-evaluation]" in push["metadata"]["annotations"]["pipelinesascode.tekton.dev/on-cel-expression"]


@pytest.mark.parametrize(
    "requested,label,expected",
    [
        ("auto", "true", "1,2"),
        ("auto", "false", "1"),
        *[(tiers, label, tiers) for tiers in ("1", "2", "1,2") for label in ("true", "false")],
        ("", "true", None),
        ("3", "true", None),
        ("2,1", "true", None),
        ("1,2", "invalid", None),
    ],
)
def test_push_tier_selection_and_registration_opt_in(tmp_path, requested, label, expected):
    pipeline = yaml.safe_load(PIPELINES[1].read_text())["spec"]["pipelineSpec"]
    step = task_map(pipeline)["select-evaluation-tiers"]["taskSpec"]["steps"][0]
    result = subprocess.run(
        [sys.executable, "-c", step["script"]],
        env={
            **os.environ,
            "TIERS": requested,
            "SHOULD_EVALUATE": label,
            "TIERS_PATH": str(tmp_path / "tiers"),
            "REGISTER_PATH": str(tmp_path / "register"),
        },
        capture_output=True,
        text=True,
        timeout=10,
    )
    if expected is None:
        assert result.returncode != 0
        assert not (tmp_path / "tiers").exists()
        assert not (tmp_path / "register").exists()
    else:
        assert result.returncode == 0, result.stderr
        assert (tmp_path / "tiers").read_text() == expected
        assert (tmp_path / "register").read_text() == ("true" if "2" in expected.split(",") else "false")


def batch_summary(state="SUCCESS"):
    return dict(
        schema_version="1.0",
        source_revision="abc",
        tiers=[1, 2],
        changed_skills=["pack/one", "pack/two"],
        results={key: {"result": "SUCCESS"} for key in ("tier1", "publication")},
        items=[
            {
                "skill_id": skill,
                "tier1": {"result": "SUCCESS"},
                "tier2": {"result": state if skill == "pack/one" else "ERROR"},
                "publication": {"result": "SUCCESS"},
            }
            for skill in ("pack/two", "pack/one")
        ],
    )


@pytest.mark.parametrize("state", ["SUCCESS", "WARNING", "FAILURE"])
def test_registration_correlates_by_id_and_keeps_completed_trial_verdicts(state):
    assert eligible_skills(batch_summary(state), "abc", ["pack/one", "pack/two"]) == {"pack/one"}


@pytest.mark.parametrize("state", ["ERROR", "SKIPPED"])
def test_registration_excludes_runtime_errors_and_unexecuted_skills(state):
    assert eligible_skills(batch_summary(state), "abc", ["pack/one", "pack/two"]) == set()


@pytest.mark.parametrize("mutation", ["revision", "missing", "duplicate", "schema", "gate", "tiers", "state"])
def test_registration_fails_closed_on_invalid_batch(mutation):
    summary = batch_summary()
    if mutation == "revision":
        summary["source_revision"] = "wrong"
    elif mutation == "missing":
        summary["items"].pop()
    elif mutation == "duplicate":
        summary["items"][1] = summary["items"][0]
    elif mutation == "schema":
        summary["schema_version"] = "unknown"
    elif mutation == "gate":
        summary["results"]["publication"]["result"] = "ERROR"
    elif mutation == "tiers":
        summary["tiers"] = [1]
    else:
        summary["items"][0]["tier2"]["result"] = "unknown"
    with pytest.raises((ValueError, KeyError, TypeError)):
        eligible_skills(summary, "abc", ["pack/one", "pack/two"])


def test_registration_updates_only_explicit_eligible_set(tmp_path, monkeypatch):
    import register_evaluation_results as register

    summary = tmp_path / "summary.json"
    summary.write_text(json.dumps(batch_summary()))
    calls = []
    monkeypatch.setattr(register, "update_skill_shas", lambda sha, **kwargs: calls.append((sha, kwargs)) or [])
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "register",
            "--current-sha",
            "abc",
            "--batch-manifest",
            str(summary),
            "--changed-skills",
            "pack/one",
            "pack/two",
        ],
    )
    assert register.main() == 0
    assert calls == [("abc", {"skills": {"pack/one"}})]
