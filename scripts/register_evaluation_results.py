#!/usr/bin/env python3
"""
Correlate the fanned-out `evaluate-skill` Matrix results back to skill
directories, then bump every discovered skill's registered SHA to the
current commit -- except skills that were evaluated this run and failed.

Used exclusively by the `update-registered-shas` task of
.tekton/aeh-fanout-pipelinerun.yaml, which runs exactly once after the
entire Matrix fanout finishes (never per fanned-out leg), so this script
always produces at most one batch of changes for a single downstream
`git commit` + `git push`.

Loop-prevention properties this script is responsible for (see
"Preventing an infinite evaluation loop" in the design plan):
  1. It registers `--current-sha` (the commit that was actually evaluated,
     i.e. parse-snapshot's `git-revision` result) -- never whatever new SHA
     the resulting bot commit itself produces.
  2. It bumps every discovered skill (not just the ones that were
     evaluated), which is a no-op for skills whose content did not change,
     but keeps the whole catalog uniformly stamped.
  3. Skills that failed evaluation are deliberately excluded from the bump,
     so they stay at their old (stale) SHA and keep getting re-flagged as
     changed -- and therefore retried -- on every subsequent run until they
     pass. Their failure is never silently masked.

`--changed-skills` and `--eval-outcomes` must be the same length and in the
same order: both are derived, in Tekton, from the same
`discover-changed-skills.results.changed-skills[*]` array (one is the literal
SUBMISSION_DIR matrix input, the other is the per-leg TEST_OUTPUT result that
Tekton aggregates into an array in matrix-combination order). Both arrays use
AEH's `submission_dir` convention (e.g. `rh-sre/cve-impact`), which
`update_skill_shas.py` matches against `SkillManifest.submission_dir`.

Exit code is always 0: a skill failing evaluation is a normal outcome
reported via the orchestrator's own TEST_OUTPUT downstream, not a failure of
this bookkeeping step.
"""

from __future__ import annotations

import argparse
import sys
from typing import List

from update_skill_shas import update_skill_shas


def _passed(test_output: str) -> bool:
    """Best-effort check of a Konflux TEST_OUTPUT JSON blob for a passing result."""
    compact = test_output.replace(" ", "")
    return '"result":"SUCCESS"' in compact


def compute_failed_skills(changed_skills: List[str], eval_outcomes: List[str]) -> set:
    if len(changed_skills) != len(eval_outcomes):
        sys.stderr.write(
            f"warning: changed-skills ({len(changed_skills)}) and "
            f"eval-outcomes ({len(eval_outcomes)}) length mismatch; "
            "treating all changed skills as failed out of caution so none "
            "are silently marked as passing.\n"
        )
        return set(changed_skills)
    return {
        skill_dir
        for skill_dir, outcome in zip(changed_skills, eval_outcomes)
        if not _passed(outcome)
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--current-sha", required=True)
    parser.add_argument("--changed-skills", nargs="*", default=[])
    parser.add_argument("--eval-outcomes", nargs="*", default=[])
    args = parser.parse_args()

    failed = compute_failed_skills(args.changed_skills, args.eval_outcomes)

    if failed:
        print("Skills that failed evaluation (left at stale SHA for automatic retry):", file=sys.stderr)
        for skill_dir in sorted(failed):
            print(f"  - {skill_dir}", file=sys.stderr)

    changed = update_skill_shas(args.current_sha, exclude=failed)

    if not changed:
        print("No skill manifests needed updating.")
    else:
        print(f"Registered {len(changed)} skill manifest(s) at {args.current_sha}:")
        for skill_dir in changed:
            print(f"  - {skill_dir}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
