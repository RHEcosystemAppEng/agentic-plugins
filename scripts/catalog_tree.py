"""
Generic Backstage/Compass catalog tree walker.

Recursively resolves ``Location.spec.targets`` starting from the repository's
root ``catalog-info.yaml``, discovering every leaf skill manifest
(``kind: AiResource``, ``spec.type: skill``). This is the single source of
truth for "which skills exist in the Compass catalog" used by:

  - scripts/update_skill_shas.py       (rewrite the registered commit SHA)
  - scripts/detect_changed_skills.py   (git-diff based change detection)
  - scripts/register_evaluation_results.py (post-fanout SHA bump/commit)

No skill or pack names are ever hardcoded here: newly added packs/skills are
picked up automatically as soon as they are wired into the ``spec.targets``
tree, per repository convention (see CLAUDE.md).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT_CATALOG_INFO = REPO_ROOT / "catalog-info.yaml"

# Matches the folded `backstage.io/source-location` annotation value, e.g.
#   url:https://gitlab.cee.redhat.com/ai5-marketplace/agentic-plugins/blob/main/rh-virt/skills/vm-create/SKILL.md
SOURCE_LOCATION_RE = re.compile(
    r"^url:(?P<repo_url>https?://\S+?)/blob/(?P<ref>[^/\s]+)/(?P<file_path>\S+)$"
)

# A "registered" ref looks like a short or full git commit SHA. Anything else
# (most commonly the literal `main`) means the skill has never been bumped by
# the bootstrap/orchestrator and must always be treated as changed.
SHORT_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


@dataclass(frozen=True)
class SkillManifest:
    """A single discovered skill leaf in the Compass catalog tree."""

    catalog_info_path: Path
    name: str
    repo_url: str
    ref: str
    file_path: str
    annotation_value: str

    @property
    def skill_dir(self) -> str:
        """Repo-relative skill directory, e.g. ``rh-virt/skills/vm-create``."""
        return str(Path(self.file_path).parent)

    @property
    def submission_dir(self) -> str:
        """
        AEH's SUBMISSION_DIR convention, e.g. ``rh-virt/vm-create`` -- i.e.
        `skill_dir` with the literal `skills` path segment removed. This is
        the identifier used everywhere skills flow through the fanout
        orchestrator pipeline (matrix SUBMISSION_DIR values, --skills/
        --exclude CLI flags, changed-skills/eval-outcomes correlation
        arrays), matching the convention the original
        per-skill IntegrationTestScenarios used
        (e.g. `SUBMISSION_DIR: "rh-sre/playbook-executor"`). `skill_dir`
        itself (the real repo path, with `skills/`) is used only for git
        operations and locating files on disk.
        """
        parts = list(Path(self.skill_dir).parts)
        if "skills" in parts:
            parts.pop(parts.index("skills"))
        return str(Path(*parts))

    @property
    def ref_is_sha(self) -> bool:
        """True if ``ref`` looks like an already-registered commit SHA."""
        return bool(SHORT_SHA_RE.match(self.ref))


def _load_yaml(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _resolve_target(location_path: Path, target: str) -> Path:
    """Resolve a `spec.targets` entry (relative to its own Location file)."""
    return (location_path.parent / target).resolve()


def _parse_source_location(annotation_value: str) -> Optional[dict]:
    m = SOURCE_LOCATION_RE.match(annotation_value.strip())
    if not m:
        return None
    return m.groupdict()


def _walk(path: Path, visited: set) -> Iterator[SkillManifest]:
    if path in visited or not path.exists():
        return
    visited.add(path)

    doc = _load_yaml(path)
    kind = (doc.get("kind") or "").strip()

    if kind == "Location":
        for target in (doc.get("spec") or {}).get("targets", []) or []:
            yield from _walk(_resolve_target(path, target), visited)
        return

    if kind == "AiResource" and ((doc.get("spec") or {}).get("type") == "skill"):
        annotations = ((doc.get("metadata") or {}).get("annotations") or {})
        raw = annotations.get("backstage.io/source-location")
        if not raw:
            return
        parsed = _parse_source_location(raw)
        if not parsed:
            return
        yield SkillManifest(
            catalog_info_path=path,
            name=(doc.get("metadata") or {}).get("name", path.parent.name),
            repo_url=parsed["repo_url"],
            ref=parsed["ref"],
            file_path=parsed["file_path"],
            annotation_value=raw.strip(),
        )
    # Other kinds (System, MCPServer, plugin AiResource, ...) are leaves this
    # tool doesn't care about - skipped silently.


def walk_catalog_tree(root_catalog_info: Path = ROOT_CATALOG_INFO) -> Iterator[SkillManifest]:
    """
    Recursively resolve `Location.spec.targets` starting at `root_catalog_info`,
    yielding every leaf `AiResource` with `spec.type: skill`.

    Traversal is generic: any `Location` target is recursed into, any
    `AiResource` skill leaf is yielded, and everything else is skipped.
    """
    yield from _walk(root_catalog_info.resolve(), set())


def discover_skills(root_catalog_info: Path = ROOT_CATALOG_INFO) -> list:
    """Materialize `walk_catalog_tree` into a list, sorted by skill_dir."""
    return sorted(walk_catalog_tree(root_catalog_info), key=lambda s: s.skill_dir)


def find_by_skill_dir(skill_dirs, root_catalog_info: Path = ROOT_CATALOG_INFO) -> list:
    """Return discovered manifests whose `skill_dir` (real repo path) is in the given set."""
    wanted = set(skill_dirs)
    return [s for s in discover_skills(root_catalog_info) if s.skill_dir in wanted]


def find_by_submission_dir(submission_dirs, root_catalog_info: Path = ROOT_CATALOG_INFO) -> list:
    """Return discovered manifests whose `submission_dir` (AEH convention) is in the given set."""
    wanted = set(submission_dirs)
    return [s for s in discover_skills(root_catalog_info) if s.submission_dir in wanted]


def _main() -> int:
    """
    CLI: by default, print discovered skills as
    `<submission_dir>\\t<skill_dir>\\t<ref>\\t<status>` for quick inspection.

    `--format json` instead prints a single-line JSON array of
    `submission_dir` values (AEH convention, e.g. `rh-sre/cve-impact`) --
    the full catalog, unconditionally, with no diffing and no label gate.
    Mirrors scripts/detect_changed_skills.py's own `--format json` output
    shape (suitable for writing directly to a Tekton array result path).
    Not used by either pipeline's Matrix source any more (both
    .tekton/skills-evaluation-push.yaml and
    .tekton/skills-evaluation-pull-request.yaml now fan out over
    discover-changed-skills' changed-only subset instead of the former
    discover-all-skills full-catalog sweep) -- kept for manual/CLI
    inspection and as the shared `discover_skills()` implementation
    underlying update_skill_shas.py/detect_changed_skills.py/
    register_evaluation_results.py.
    """
    parser = argparse.ArgumentParser(description=_main.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--format", choices=["lines", "json"], default="lines",
        help="'lines' (default, tab-separated inspection format) or 'json' "
             "(single-line JSON array of submission_dir values)",
    )
    args = parser.parse_args()

    skills = discover_skills()

    if args.format == "json":
        sys.stdout.write(json.dumps([skill.submission_dir for skill in skills]))
    else:
        for skill in skills:
            status = "registered" if skill.ref_is_sha else "unregistered"
            print(f"{skill.submission_dir}\t{skill.skill_dir}\t{skill.ref}\t{status}")

    print(f"\n{len(skills)} skill(s) discovered in the Compass catalog tree.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(_main())
