#!/usr/bin/env python3
"""
Correlate the fanned-out `evaluate-skill` Matrix results back to skill
directories, then bump every discovered skill's registered SHA to the
current commit -- except skills that hit a RUNTIME error this run (as
opposed to skills that were legitimately evaluated and simply scored a
WARNING/FAILURE verdict; those still get bumped, see below).

Used exclusively by the `update-registered-shas` task (push pipeline only)
of .tekton/skills-evaluation-push.yaml (formerly a standalone
.tekton/aeh-fanout-pipelinerun.yaml, now folded directly into the push
build pipeline -- see that file's header), which runs exactly once after
the entire `evaluate-skill` Matrix (`.tekton/tasks/aeh-skill-eval.yaml`)
finishes (never per fanned-out leg), so this script always produces at
most one batch of changes for a single downstream `git commit` + `git push`.

`--changed-skills`/`--eval-outcomes` are `discover-changed-skills.results.
changed-skills[*]` paired with every leg's `TEST_OUTPUT_TIER_B` from that
same changed-skills-scoped `evaluate-skill` Matrix (both arrays are the
same length/order, since both are derived from that same Matrix). Note
`update_skill_shas()` below is still called with `skills=None`, i.e. it
still considers bumping EVERY discovered skill in the full catalog to
`--current-sha` (not just the changed-skills subset that was actually
evaluated this run) -- `--changed-skills`/`--eval-outcomes` are used ONLY
to compute the `exclude` set of skills that hit a runtime error, never to
narrow which skills get bumped. This is deliberate: it keeps the whole
catalog uniformly stamped on every run where evaluation wasn't itself
skipped (see loop-prevention property 2 below), even though only the
changed subset was actually fanned out over this time. A leg whose Tier B
chain was flag-skipped this run (not applicable) emits a `SKIPPED`
result, which `_had_runtime_error` below correctly does NOT treat as a
runtime failure (see that function), so such a skill is still included
in the SHA bump exactly as before.

RUNTIME ERROR vs EVALUATION OUTCOME (important distinction):
  - SUCCESS / WARNING / FAILURE all mean the skill's evaluation genuinely
    ran to completion and produced a real verdict -- these ALWAYS bump the
    SHA, even when the verdict itself is negative (WARNING/FAILURE),
    because re-running the same content again won't produce a different
    verdict without an actual code change; leaving it stale would just
    cause it to be pointlessly re-evaluated forever.
  - ERROR means the merged task (.tekton/tasks/aeh-skill-eval.yaml) hit a
    RUNTIME failure (a step crashed) rather than completing evaluation --
    these are the ONLY outcomes excluded from the bump, so they keep
    getting re-flagged as changed and retried on every subsequent run
    until the underlying infra/transient issue is fixed. Note this is
    distinct from a `SKIPPED` result (that leg's Tier B chain simply
    wasn't opted in this run -- should-evaluate/is-changed weren't both
    true) -- SKIPPED is never a runtime failure and is always included in
    the bump. The merged task guarantees every matrix leg always reaches
    its final `emit-tier-b` step and always produces exactly one
    well-formed TEST_OUTPUT_TIER_B (SUCCESS/WARNING/FAILURE/ERROR/
    SKIPPED) via `onError: continue` on every earlier step -- so a
    runtime crash in one leg is converted into a controlled ERROR signal
    instead of leaving that leg's TaskRun (and the Matrix PipelineTask as
    a whole) failed, which would otherwise risk skipping this very task.

Loop-prevention properties this script is responsible for (see
"Preventing an infinite evaluation loop" in the design plan):
  1. It registers `--current-sha` (the commit that was actually evaluated,
     i.e. parse-snapshot's `git-revision` result) -- never whatever new SHA
     the resulting bot commit itself produces.
  2. It bumps every discovered skill (not just the ones that were
     evaluated), which is a no-op for skills whose content did not change,
     but keeps the whole catalog uniformly stamped.
  3. Skills that hit a runtime error are deliberately excluded from the
     bump, so they stay at their old (stale) SHA and keep getting
     re-flagged as changed -- and therefore retried -- on every subsequent
     run until they complete a real evaluation. Their runtime error is
     never silently masked.

`--changed-skills` and `--eval-outcomes` must be the same length and in the
same order: both are derived, in Tekton, from the same
`discover-changed-skills.results.changed-skills[*]` array (one is the literal
SUBMISSION_DIR matrix input, the other is the per-leg TEST_OUTPUT result that
Tekton aggregates into an array in matrix-combination order). Both arrays use
AEH's `submission_dir` convention (e.g. `rh-sre/cve-impact`), which
`update_skill_shas.py` matches against `SkillManifest.submission_dir`.

Exit code is always 0: a skill's evaluation outcome (or even a runtime
error) is a normal thing for this bookkeeping step to observe and act on,
not a failure of the bookkeeping itself.
"""

from __future__ import annotations

import argparse
import sys
from typing import List

from update_skill_shas import update_skill_shas


def _had_runtime_error(test_output: str) -> bool:
    """
    True only for a RUNTIME error (result=="ERROR"), never for a
    legitimate evaluation verdict (SUCCESS/WARNING/FAILURE all return
    False here -- see module docstring for why). Also treats a
    missing/empty outcome as a runtime error, defensively.
    """
    compact = test_output.replace(" ", "")
    if not compact:
        return True
    return '"result":"ERROR"' in compact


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
    return {
        skill_dir
        for skill_dir, outcome in zip(changed_skills, eval_outcomes)
        if _had_runtime_error(outcome)
    }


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
