#!/usr/bin/env python3
"""Register evaluated source revisions after the push pipeline's result gates.

The changed-skill array and Tier 2 outcomes must be aligned. Runtime ERROR,
missing, or invalid outcomes leave those skills at their previous SHA for retry.
Completed SUCCESS, WARNING, FAILURE, and unrequested SKIPPED outcomes do not
exclude registration. The task invokes this script only when Tier 2 was selected
and the static and required-publication gates passed.

Registration updates the catalog through update_skill_shas, excluding runtime
failures. The consuming task creates one bookkeeping commit with [skip-fanout].
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List

from update_skill_shas import update_skill_shas


def _had_runtime_error(test_output: str) -> bool:
    """Treat missing or invalid outcomes as runtime errors rather than completed evaluation."""
    try:
        result = json.loads(test_output)["result"]
        return result not in {"SUCCESS", "WARNING", "FAILURE", "SKIPPED"}
    except (ValueError, KeyError, TypeError):
        return True


def compute_runtime_failures(changed_skills: List[str], eval_outcomes: List[str]) -> set:
    """Return the subset of `changed_skills` whose evaluation hit a runtime error."""
    if len(changed_skills) != len(eval_outcomes):
        sys.stderr.write(
            f"warning: changed-skills ({len(changed_skills)}) and "
            f"eval-outcomes ({len(eval_outcomes)}) length mismatch; "
            "treating all changed skills as runtime failures out of caution "
            "so none are silently registered without a real result.\n"
        )
        return set(changed_skills)
    return {skill_dir for skill_dir, outcome in zip(changed_skills, eval_outcomes) if _had_runtime_error(outcome)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--current-sha", required=True)
    parser.add_argument("--changed-skills", nargs="*", default=[])
    parser.add_argument("--eval-outcomes", nargs="*", default=[])
    args = parser.parse_args()

    runtime_failures = compute_runtime_failures(args.changed_skills, args.eval_outcomes)

    if runtime_failures:
        print("Skills with a runtime error this run (left at stale SHA for automatic retry):", file=sys.stderr)
        for skill_dir in sorted(runtime_failures):
            print(f"  - {skill_dir}", file=sys.stderr)

    changed = update_skill_shas(args.current_sha, exclude=runtime_failures)

    if not changed:
        print("No skill manifests needed updating.")
    else:
        print(f"Registered {len(changed)} skill manifest(s) at {args.current_sha}:")
        for skill_dir in changed:
            print(f"  - {skill_dir}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
