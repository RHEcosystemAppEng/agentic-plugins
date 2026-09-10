#!/usr/bin/env python3
"""
Aggregate an overall Konflux TEST_OUTPUT from a set of per-skill evaluation
outcomes.

Shared by both aggregator tasks in .tekton/skills-evaluation-push.yaml and
.tekton/skills-evaluation-pull-request.yaml, both of which now consume the
single `evaluate-skill` Matrix's (`.tekton/tasks/aeh-skill-eval.yaml`)
per-leg results over the FULL catalog:
  - `gate-tier-a-results` (Tier A, non-LLM checks -- clone-repo/
    security-scan/skillmd-scan -- via `evaluate-skill.results.TEST_OUTPUT_TIER_A`):
    passes --fail-on-non-success so a genuine failure hard-fails the
    pipeline. Every leg's Tier A check always actually ran, so there is no
    `SKIPPED` sentinel to filter here.
  - `emit-eval-result` (Tier B/LLM chain, push-to-main only, via
    `evaluate-skill.results.TEST_OUTPUT_TIER_B`): never passes
    --fail-on-non-success, staying purely informational, exactly as this
    script's predecessor task (`emit-result` in the now-removed
    .tekton/aeh-fanout-pipelinerun.yaml) always was. Since the Matrix now
    spans the FULL catalog rather than just changed skills, most legs'
    TEST_OUTPUT_TIER_B here will be a `{"result": "SKIPPED", ...}`
    sentinel (that leg's Tier B chain wasn't opted in this run -- see
    aeh-skill-eval.yaml's header) -- these are filtered out below before
    computing pass/fail counts, so this still only reports on skills whose
    Tier B chain actually ran.

If the (post-SKIPPED-filtering) skills list is empty, the run trivially
succeeds (nothing needed evaluation). Otherwise the aggregate result is
SUCCESS only if every remaining skill's own TEST_OUTPUT reported
`"result":"SUCCESS"`.

`--changed-skills` and `--eval-outcomes` must be the same length and in the
same order (the flag names are unchanged from this script's original
Tier-B-only use, but work identically for the full-catalog list every
caller now passes).
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from typing import List, Tuple


def _passed(test_output: str) -> bool:
    return '"result":"SUCCESS"' in test_output.replace(" ", "")


def _is_skipped(test_output: str) -> bool:
    """
    True only for the "not applicable this run" sentinel a leg's
    TEST_OUTPUT_TIER_B emits when should-evaluate/is-changed weren't
    both true (see aeh-skill-eval.yaml's emit-tier-b step) -- never for
    a genuine SUCCESS/WARNING/FAILURE/ERROR verdict. TEST_OUTPUT_TIER_A
    never produces this sentinel (the Tier A checks always actually run),
    so this is a no-op filter for gate-tier-a-results' use.
    """
    return '"result":"SKIPPED"' in test_output.replace(" ", "")


def build_test_output(changed_skills: List[str], eval_outcomes: List[str], should_evaluate: bool = True) -> dict:
    timestamp = datetime.datetime.now(datetime.timezone.utc).isoformat()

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

    # Filter out legs whose Tier B chain was flag-skipped this run
    # (not applicable) before computing anything else -- these are never
    # failures. This is also what makes the "nothing to evaluate" trivial
    # case below reachable now that the Matrix spans the full catalog
    # (changed_skills/eval_outcomes are no longer ever a literal empty
    # list on their own).
    evaluated: List[Tuple[str, str]] = [
        (s, o) for s, o in zip(changed_skills, eval_outcomes) if not _is_skipped(o)
    ]

    if not evaluated:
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

    failed = [s for s, o in evaluated if not _passed(o)]
    note = f"Evaluated {len(evaluated)} changed skill(s); {len(failed)} failed."
    if failed:
        note += f" Failed: {', '.join(sorted(failed))}"

    return {
        "result": "FAILURE" if failed else "SUCCESS",
        "timestamp": timestamp,
        "note": note,
        "successes": len(evaluated) - len(failed),
        "failures": len(failed),
        "warnings": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--changed-skills", nargs="*", default=[])
    parser.add_argument("--eval-outcomes", nargs="*", default=[])
    parser.add_argument(
        "--should-evaluate", default="true",
        help="'true'/'false' from check-pr-label; only affects the note text when nothing was evaluated",
    )
    parser.add_argument("--output", help="Write JSON to this file instead of stdout (e.g. a Tekton result path)")
    parser.add_argument(
        "--fail-on-non-success", action="store_true",
        help=(
            "Exit 1 if the aggregated result isn't SUCCESS, AFTER writing the "
            "TEST_OUTPUT payload (Tekton records a step's results file "
            "regardless of its exit code, so writing-then-failing is safe). "
            "Used by 'gate-tier-a-results' to hard-fail the pipeline on a "
            "genuine Tier A-check failure; 'emit-eval-result' never passes "
            "this flag and always exits 0 (informational only)."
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
