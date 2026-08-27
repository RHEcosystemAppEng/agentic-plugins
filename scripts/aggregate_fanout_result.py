#!/usr/bin/env python3
"""
Aggregate the fanout orchestrator's overall Konflux TEST_OUTPUT from the
per-skill evaluation outcomes.

Used by the `emit-result` task of .tekton/aeh-fanout-pipelinerun.yaml. If no
skills changed this run, the run trivially succeeds (nothing needed
evaluation). Otherwise the aggregate result is SUCCESS only if every changed
skill's own TEST_OUTPUT reported `"result":"SUCCESS"`.

`--changed-skills` and `--eval-outcomes` must be the same length and in the
same order, exactly as required by scripts/register_evaluation_results.py.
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
    args = parser.parse_args()

    payload = json.dumps(
        build_test_output(args.changed_skills, args.eval_outcomes, should_evaluate=args.should_evaluate == "true")
    )

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(payload)
    else:
        print(payload)

    return 0


if __name__ == "__main__":
    sys.exit(main())
