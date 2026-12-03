#!/usr/bin/env python3
"""
Bump the registered commit SHA in skill `catalog-info.yaml` source-location
annotations.

Rewrites the `blob/<ref>/` segment of each discovered skill's
`backstage.io/source-location` annotation to `blob/<sha>/`, via a targeted
raw-text substring replace (never a full YAML re-dump), so formatting and
comments are preserved byte-for-byte outside of the changed segment.

`--skills`/`--exclude` identify skills in AEH's `submission_dir` convention
(e.g. `rh-sre/cve-impact`, NOT the real repo path `rh-sre/skills/cve-impact`)
-- the same identifier used for matrix SUBMISSION_DIR values and the
changed-skills/eval-outcomes correlation arrays throughout the fanout
orchestrator. See `catalog_tree.SkillManifest` for why these two forms
differ.

Usage:
    # One-time bootstrap: register every discovered skill at main's tip
    uv run python scripts/update_skill_shas.py "$(git rev-parse --short main)"

    # Bump only an explicit subset
    uv run python scripts/update_skill_shas.py <sha> --skills rh-sre/cve-impact,rh-virt/vm-create

    # Bump everything except a subset (used by the fanout orchestrator to
    # skip skills that failed evaluation this run)
    uv run python scripts/update_skill_shas.py <sha> --exclude rh-sre/cve-impact

Default (no --skills/--exclude): bump every skill discovered in the Compass
catalog tree (see catalog_tree.py).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable, Optional

from catalog_tree import SkillManifest, discover_skills


def _bump(manifest: SkillManifest, sha: str) -> bool:
    """Rewrite `manifest`'s catalog-info.yaml in place. Returns True if changed."""
    old_segment = f"/blob/{manifest.ref}/"
    new_segment = f"/blob/{sha}/"
    if old_segment == new_segment:
        return False

    text = manifest.catalog_info_path.read_text(encoding="utf-8")
    old_annotation = manifest.annotation_value
    if old_annotation not in text:
        raise RuntimeError(
            f"Could not locate expected source-location annotation in "
            f"{manifest.catalog_info_path}"
        )
    new_annotation = old_annotation.replace(old_segment, new_segment, 1)
    new_text = text.replace(old_annotation, new_annotation, 1)
    if new_text == text:
        return False
    manifest.catalog_info_path.write_text(new_text, encoding="utf-8")
    return True


def update_skill_shas(
    sha: str,
    skills: Optional[set] = None,
    exclude: Optional[Iterable[str]] = None,
) -> list:
    """
    Bump discovered skills to `sha`.

    - `skills=None` (default): consider every skill discovered in the catalog
      tree; `skills={...}` narrows to an explicit subset, identified by
      `submission_dir` (e.g. `rh-sre/cve-impact`).
    - `exclude`: `submission_dir`s to skip regardless of `skills` (e.g.
      skills that failed evaluation this run).

    Returns the list of `submission_dir`s actually changed on disk.
    """
    exclude_set = set(exclude) if exclude else set()
    changed = []
    for manifest in discover_skills():
        if skills is not None and manifest.submission_dir not in skills:
            continue
        if manifest.submission_dir in exclude_set:
            continue
        if _bump(manifest, sha):
            changed.append(manifest.submission_dir)
    return changed


def _parse_csv(value: Optional[str]) -> Optional[set]:
    if not value:
        return None
    return {v.strip() for v in value.split(",") if v.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sha", help="git commit SHA (short or full) to register, e.g. $(git rev-parse --short main)")
    parser.add_argument("--skills", help="Comma-separated explicit subset of submission_dirs to bump, e.g. rh-sre/cve-impact (default: all discovered)")
    parser.add_argument("--exclude", help="Comma-separated submission_dirs to skip (e.g. skills that failed evaluation)")
    args = parser.parse_args()

    changed = update_skill_shas(
        args.sha,
        skills=_parse_csv(args.skills),
        exclude=_parse_csv(args.exclude),
    )

    if not changed:
        print("No skill manifests needed updating.")
        return 0

    print(f"Updated {len(changed)} skill manifest(s) to {args.sha}:")
    for skill_dir in changed:
        print(f"  - {skill_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
