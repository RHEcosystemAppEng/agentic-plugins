#!/usr/bin/env python3
"""
Aggregate an overall Konflux TEST_OUTPUT from a set of per-skill evaluation
outcomes.

Shared by both tiers' aggregator tasks in .tekton/skills-evaluation-push.yaml
and .tekton/skills-evaluation-pull-request.yaml:
  - `gate-tier-a-results` (Tier A, non-LLM checks over the FULL
    catalog): passes --fail-on-non-success so a genuine failure hard-fails
    the pipeline.
  - `emit-eval-result` (Tier B, LLM checks over changed skills
    only, push-to-main only): never passes --fail-on-non-success, staying
    purely informational, exactly as this script's predecessor task
    (`emit-result` in the now-removed .tekton/aeh-fanout-pipelinerun.yaml)
    always was.

If the skills list is empty, the run trivially succeeds (nothing needed
evaluation). Otherwise the aggregate result is SUCCESS only if every skill's
own TEST_OUTPUT reported `"result":"SUCCESS"`.

`--changed-skills` and `--eval-outcomes` must be the same length and in the
same order (the flag names are unchanged from this script's original
Tier-B-only use, but work identically for Tier A's "all skills" list).
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from typing import List


def _passed(test_output: str) -> bool:
    return '"result":"SUCCESS"' in test_output.replace(" ", "")


def build_test_output(changed_skills: List[str], eval_outcomes: List[str], should_evaluate: bool = True) -> dict:
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

    if not changed_skills:
        note = (
            "No skills changed since their registered SHA; nothing to evaluate."
            if should_evaluate
            else "Evaluation skipped: the merged MR for this commit was not labeled "
            "'evaluate' (or no merged MR was found at all)."
        )
        return {
            "result": "SUCCESS",
            "timestamp": timestamp,
            "note": note,
            "successes": 0,
            "failures": 0,
            "warnings": 0,
        }

    if len(changed_skills) != len(eval_outcomes):
        return {
            "result": "ERROR",
            "timestamp": timestamp,
            "note": (
                f"changed-skills ({len(changed_skills)}) and eval-outcomes "
                f"({len(eval_outcomes)}) length mismatch; cannot determine outcome."
            ),
            "successes": 0,
            "failures": 0,
            "warnings": len(changed_skills),
        }

    failed = [s for s, o in zip(changed_skills, eval_outcomes) if not _passed(o)]
    note = f"Evaluated {len(changed_skills)} changed skill(s); {len(failed)} failed."
    if failed:
        note += f" Failed: {', '.join(sorted(failed))}"

    return {
        "result": "FAILURE" if failed else "SUCCESS",
        "timestamp": timestamp,
        "note": note,
        "successes": len(changed_skills) - len(failed),
        "failures": len(failed),
        "warnings": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--changed-skills", nargs="*", default=[])
    parser.add_argument("--eval-outcomes", nargs="*", default=[])
    parser.add_argument(
        "--should-evaluate", default="true",
        help="'true'/'false' from check-pr-label; only affects the note text when changed-skills is empty",
    )
    parser.add_argument("--output", help="Write JSON to this file instead of stdout (e.g. a Tekton result path)")
    parser.add_argument(
        "--fail-on-non-success", action="store_true",
        help=(
            "Exit 1 if the aggregated result isn't SUCCESS, AFTER writing the "
            "TEST_OUTPUT payload (Tekton records a step's results file "
            "regardless of its exit code, so writing-then-failing is safe). "
            "Used by Tier A's 'gate-tier-a-results' aggregator to "
            "hard-fail the pipeline on a genuine failure; Tier B's "
            "'emit-eval-result' never passes this flag and always "
            "exits 0 (informational only)."
        ),
    )
    args = parser.parse_args()

    result = build_test_output(args.changed_skills, args.eval_outcomes, should_evaluate=args.should_evaluate == "true")
    payload = json.dumps(result)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(payload)
    else:
        print(payload)

    if args.fail_on_non_success and result["result"] != "SUCCESS":
        sys.stderr.write(f"gate: aggregated result is {result['result']!r}, not SUCCESS -- failing.\n")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
