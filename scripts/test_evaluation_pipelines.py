"""Pipeline compatibility with released bundles and explicit evaluation selection."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from register_evaluation_results import compute_runtime_failures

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
        if reference["name"] == "aggregate-fanout-result":
            assert contract["params"]["changed-skills"] == "array"
            assert contract["params"]["eval-outcomes"] == "array"
            assert not task.get("workspaces")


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
    assert params["evaluation-image"]["default"] == CONTRACTS["aeh-skill-eval"]["images"]["evaluation-image"]
    assert params["trial-image"]["default"] == CONTRACTS["aeh-skill-eval"]["images"]["aeh-image"]
    assert values["evaluation-image"] == "$(params.evaluation-image)"
    assert values["aeh-image"] == "$(params.trial-image)"
    assert not any("api-key" in name.lower().replace("_", "-") for name in params)
    assert tasks["discover-changed-skills"]["runAfter"] == ["clone-repository"]
    assert values["source-artifact"] == "$(tasks.clone-repository.results.SOURCE_ARTIFACT)"
    assert tasks["evaluate-skill"]["matrix"]["params"] == [
        {"name": "submission-dir", "value": "$(tasks.discover-changed-skills.results.changed-skills[*])"}
    ]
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


@pytest.mark.parametrize(
    "name,result,blocking",
    [
        ("gate-tier-a-results", "TEST_OUTPUT_TIER_A", "true"),
        ("emit-eval-result", "TEST_OUTPUT_TIER_B", "false"),
        ("gate-publication-results", "TEST_OUTPUT_PUBLICATION", "true"),
    ],
)
def test_aggregators_consume_the_aligned_matrix_results(pipeline, name, result, blocking):
    tasks = task_map(pipeline)
    gate = tasks[name]
    assert gate["runAfter"] == ["evaluate-skill"]
    assert parameters(gate["taskRef"]["params"])["bundle"] == CONTRACTS["aggregate-fanout-result"]["bundle"]
    assert parameters(gate["params"]) == {
        "changed-skills": tasks["evaluate-skill"]["matrix"]["params"][0]["value"],
        "eval-outcomes": f"$(tasks.evaluate-skill.results.{result}[*])",
        "fail-on-non-success": blocking,
    }
    assert f"$(tasks.{name}.results.TEST_OUTPUT)" in list(strings(pipeline["results"]))


def test_push_registration_waits_for_static_and_publication_gates():
    push = yaml.safe_load(PIPELINES[1].read_text())
    tasks = task_map(push["spec"]["pipelineSpec"])
    register = tasks["update-registered-shas"]
    assert set(register["runAfter"]) == {"evaluate-skill", "gate-tier-a-results", "gate-publication-results"}
    assert (
        parameters(register["params"])["should-evaluate"] == "$(tasks.select-evaluation-tiers.results.should-register)"
    )
    assert parameters(register["params"])["eval-outcomes"] == "$(tasks.evaluate-skill.results.TEST_OUTPUT_TIER_B[*])"
    assert "[skip-fanout]" in push["metadata"]["annotations"]["pipelinesascode.tekton.dev/on-cel-expression"]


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


@pytest.mark.parametrize("outcome", ["", "invalid", "null", "[]", "{}", '{"result":"ERROR"}', '{"result":"unknown"}'])
def test_registration_excludes_invalid_or_runtime_error_results(outcome):
    assert compute_runtime_failures(["pack/skill"], [outcome]) == {"pack/skill"}


@pytest.mark.parametrize("state", ["SUCCESS", "WARNING", "FAILURE", "SKIPPED"])
def test_registration_keeps_completed_policy_results(state):
    assert compute_runtime_failures(["pack/skill"], [json.dumps({"result": state}, indent=2)]) == set()


def test_registration_excludes_all_changed_skills_when_results_are_missing():
    assert compute_runtime_failures(["pack/one", "pack/two"], [json.dumps({"result": "SUCCESS"})]) == {
        "pack/one",
        "pack/two",
    }
