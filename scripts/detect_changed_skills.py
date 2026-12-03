#!/usr/bin/env python3
"""
Detect which Compass-registered skills changed since their last registered
commit SHA.

Output identifiers are in AEH's `submission_dir` convention (e.g.
`rh-sre/playbook-executor`, matching what the original per-skill
IntegrationTestScenarios used as `SUBMISSION_DIR`) -- NOT the real repo path
(`rh-sre/skills/playbook-executor`). See `catalog_tree.SkillManifest` for
why these two forms differ and where each is used.

For every skill discovered via `catalog_tree.discover_skills()`:
  - If the skill's registered `ref` is not a resolved commit SHA (e.g. it is
    still the literal `main`, meaning it was never bootstrapped/evaluated),
    it is always reported as changed.
  - Otherwise, runs:

        git diff --quiet <registered-sha> <current-sha> \\
            -- <skill-dir> ':!<skill-dir>/catalog-info.yaml'

    exactly as specified in the design plan, with the skill's own
    `catalog-info.yaml` excluded from the diffed pathspec. This exclusion is
    the primary loop-prevention mechanism: the SHA-registration commit made
    by scripts/register_evaluation_results.py only ever touches
    `catalog-info.yaml` files, so it can never itself cause a skill to be
    re-flagged as changed on a subsequent run.

Requires a full (non-shallow) local clone containing both the registered SHA
and the current SHA in its history.

Usage:
    uv run python scripts/detect_changed_skills.py --current-sha <sha>
    uv run python scripts/detect_changed_skills.py --current-sha <sha> --format json
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import List

from catalog_tree import REPO_ROOT, SkillManifest, discover_skills


def _skill_changed(manifest: SkillManifest, current_sha: str, repo_root: Path) -> bool:
    if not manifest.ref_is_sha:
        return True  # never registered/evaluated -> always (re-)evaluate

    if manifest.ref == current_sha:
        return False  # already up to date, nothing to compare

    exclude_pathspec = f":!{manifest.skill_dir}/catalog-info.yaml"
    cmd = [
        "git", "-C", str(repo_root), "diff", "--quiet",
        manifest.ref, current_sha, "--", manifest.skill_dir, exclude_pathspec,
    ]
    result = subprocess.run(cmd, capture_output=True)

    if result.returncode not in (0, 1):
        # Unexpected git error (e.g. unknown revision in a too-shallow clone).
        # Fail safe: treat as changed so it doesn't get silently skipped.
        sys.stderr.write(
            f"warning: git diff failed for {manifest.skill_dir} "
            f"({manifest.ref}..{current_sha}), treating as changed: "
            f"{result.stderr.decode(errors='replace').strip()}\n"
        )
        return True

    return result.returncode == 1


def detect_changed_skills(
    current_sha: str,
    repo_root: Path = REPO_ROOT,
) -> List[str]:
    """
    Return skills (in `submission_dir` form, e.g. `rh-sre/playbook-executor`)
    that changed since their registered SHA.
    """
    discovered = discover_skills()
    return [
        manifest.submission_dir
        for manifest in discovered
        if _skill_changed(manifest, current_sha, repo_root)
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--current-sha", required=True,
        help="Commit SHA under evaluation, e.g. from parse-snapshot's git-revision result",
    )
    parser.add_argument(
        "--repo-root", default=str(REPO_ROOT),
        help="Path to a full (non-shallow) clone of the repo (default: this checkout)",
    )
    parser.add_argument(
        "--format", choices=["lines", "json"], default="lines",
        help="'lines' (default, one skill dir per stdout line) or 'json' (single-line JSON array, "
             "suitable for writing directly to a Tekton array result path)",
    )
    args = parser.parse_args()

    changed = detect_changed_skills(args.current_sha, Path(args.repo_root))

    if args.format == "json":
        sys.stdout.write(json.dumps(changed))
    else:
        for skill_dir in changed:
            print(skill_dir)

    sys.stderr.write(f"{len(changed)} skill(s) changed since their registered SHA.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
