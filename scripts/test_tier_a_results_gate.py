"""Exercise the actual inline Tier A gates with expanded Tekton array arguments."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PIPELINES = [
    ".tekton/skills-evaluation-pull-request.yaml",
    ".tekton/skills-evaluation-push.yaml",
]


@pytest.fixture(params=PIPELINES, ids=["pull-request", "push"])
def gate(request):
    pipeline = yaml.safe_load((ROOT / request.param).read_text())["spec"][
        "pipelineSpec"
    ]
    tasks = {task["name"]: task for task in pipeline["tasks"]}
    gate = tasks["gate-tier-a-results"]
    matrix_input = tasks["evaluate-skill"]["matrix"]["params"][0]["value"]
    params = {param["name"]: param["value"] for param in gate["params"]}
    assert params["expected-skills"] == matrix_input
    assert (
        params["eval-outcomes"]
        == "$(tasks.evaluate-skill.results.TEST_OUTPUT_TIER_A[*])"
    )
    assert {p["name"]: p["type"] for p in gate["taskSpec"]["params"]} == {
        "expected-skills": "array",
        "eval-outcomes": "array",
    }
    step = gate["taskSpec"]["steps"][0]
    assert step["command"] == ["python3", "-c"]
    assert step["args"][1:] == [
        "$(params.expected-skills[*])",
        "--",
        "$(params.eval-outcomes[*])",
    ]
    return step["args"][0]


def run_gate(script, skills, outcomes):
    return subprocess.run(
        [sys.executable, "-c", script, *skills, "--", *outcomes],
        capture_output=True,
        text=True,
        timeout=10,
    )


@pytest.mark.parametrize("count", [0, 1, 36])
def test_all_discovered_skills_succeed(gate, count):
    skills = [f"pack/skill-{index}" for index in range(count)]
    result = run_gate(gate, skills, [json.dumps({"result": "SUCCESS"})] * count)
    assert result.returncode == 0, result.stderr
    assert f"{count} skill(s), 0 non-success result(s)" in result.stdout


@pytest.mark.parametrize("expected,received", [(36, 35), (1, 2), (1, 0), (0, 1)])
def test_missing_and_extra_results_fail(gate, expected, received):
    skills = [f"pack/skill-{index}" for index in range(expected)]
    result = run_gate(gate, skills, [json.dumps({"result": "SUCCESS"})] * received)
    assert result.returncode != 0
    assert f"expected {expected} skill results, received {received}" in result.stderr


@pytest.mark.parametrize(
    "outcome",
    [
        {"result": "FAILURE"},
        {"result": "WARNING"},
        {"result": "ERROR"},
        {"result": "SKIPPED"},
        {},
        [],
        None,
    ],
)
def test_non_success_results_fail(gate, outcome):
    result = run_gate(gate, ["pack/skill"], [json.dumps(outcome)])
    assert result.returncode != 0
    assert "1 non-success result(s)" in result.stdout


def test_invalid_json_fails(gate):
    result = run_gate(gate, ["pack/skill"], ["invalid-json"])
    assert result.returncode != 0
    assert "invalid JSON" in result.stderr
