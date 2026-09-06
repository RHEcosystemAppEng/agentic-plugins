#!/usr/bin/env python3
"""
Validate the Compass plugin/skill lifecycle ceiling.

Per the Publication ADR, a plugin's `spec.lifecycle` is the *ceiling* for all
of its child skills: a skill cannot be more mature than the pack it belongs
to. This script walks each pack `Location`'s `spec.targets` directly and
fails if any non-deprecated skill outranks its (non-deprecated) plugin.

Do NOT use scripts/catalog_tree.py for this: that walker only yields skill
leaves and silently skips plugin AiResources, so it never sees the ceiling.

See AIDocs/plans/compass-lifecycle-ceiling-validation.md (marketplace-dev
repo) for the full design.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
ROOT_CATALOG_INFO = REPO_ROOT / "catalog-info.yaml"

# Ordered lifecycle states only. `deprecated` is terminal and intentionally
# excluded: deprecated skills/plugins are skipped, never ranked.
LIFECYCLE_RANK = {
    "development": 0,
    "beta": 1,
    "production": 2,
}
DEPRECATED_LIFECYCLE = "deprecated"
DEFAULT_LIFECYCLE = "development"


def _load_yaml(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _resolve_target(location_path: Path, target: str) -> Path:
    """Resolve a `spec.targets` entry relative to its own Location file."""
    return (location_path.parent / target).resolve()


def _load_targets(location_path: Path, location_doc: dict) -> list[dict]:
    """Load the parsed docs for a Location's direct `spec.targets` entries."""
    targets = (location_doc.get("spec") or {}).get("targets", []) or []
    docs = []
    for target in targets:
        target_path = _resolve_target(location_path, target)
        if target_path.exists():
            docs.append(_load_yaml(target_path))
    return docs


def discover_packs(root_catalog_info: Path = ROOT_CATALOG_INFO) -> list[tuple[str, list[dict]]]:
    """
    Discover Compass "pack" Locations under the root catalog-info.yaml.

    A root target counts as a pack Location when it is itself a `Location`
    whose own targets include at least one `AiResource` -- this naturally
    excludes non-pack Locations like `system.yaml` (kind: System) and
    `mcps/catalog-info.yaml` (targets are all kind: MCPServer), with no
    pack names hardcoded.

    Returns a list of (pack_name, target_docs) tuples.
    """
    root_doc = _load_yaml(root_catalog_info)
    root_targets = (root_doc.get("spec") or {}).get("targets", []) or []

    packs = []
    for target in root_targets:
        location_path = _resolve_target(root_catalog_info, target)
        if not location_path.exists():
            continue

        location_doc = _load_yaml(location_path)
        if location_doc.get("kind") != "Location":
            continue

        pack_target_docs = _load_targets(location_path, location_doc)
        if not any(doc.get("kind") == "AiResource" for doc in pack_target_docs):
            continue

        pack_name = (location_doc.get("metadata") or {}).get("name", location_path.parent.name)
        packs.append((pack_name, pack_target_docs))
    return packs


def _resource_type(doc: dict) -> Optional[str]:
    if doc.get("kind") != "AiResource":
        return None
    return (doc.get("spec") or {}).get("type")


def _lifecycle_of(doc: dict) -> str:
    return ((doc.get("spec") or {}).get("lifecycle") or DEFAULT_LIFECYCLE).strip()


def evaluate_pack(pack_name: str, target_docs: list[dict]) -> tuple[list[str], list[str]]:
    """
    Check one pack's plugin lifecycle ceiling against its child skills.

    Pure function over already-parsed target docs (no filesystem access),
    so unit tests can build fixtures as plain dicts.

    Returns (errors, warnings).
    """
    plugin_doc = next((d for d in target_docs if _resource_type(d) == "plugin"), None)
    if plugin_doc is None:
        return [], [f"{pack_name}: no plugin AiResource target found (pack not in Compass plugin model)"]

    plugin_lifecycle = _lifecycle_of(plugin_doc)
    if plugin_lifecycle == DEPRECATED_LIFECYCLE:
        return [], []  # retired-pack hygiene is out of scope

    if plugin_lifecycle not in LIFECYCLE_RANK:
        return [f"{pack_name}: plugin lifecycle '{plugin_lifecycle}' is not a recognized value"], []

    plugin_rank = LIFECYCLE_RANK[plugin_lifecycle]
    errors: list[str] = []
    for skill_doc in target_docs:
        if _resource_type(skill_doc) != "skill":
            continue
        skill_name = (skill_doc.get("metadata") or {}).get("name", "<unknown>")
        skill_lifecycle = _lifecycle_of(skill_doc)
        if skill_lifecycle == DEPRECATED_LIFECYCLE:
            continue
        if skill_lifecycle not in LIFECYCLE_RANK:
            errors.append(f"{pack_name}: skill {skill_name} lifecycle '{skill_lifecycle}' is not a recognized value")
            continue
        if LIFECYCLE_RANK[skill_lifecycle] > plugin_rank:
            errors.append(
                f"{pack_name}: skill {skill_name} lifecycle={skill_lifecycle} "
                f"exceeds plugin lifecycle={plugin_lifecycle}"
            )
    return errors, []


def validate_all(root_catalog_info: Path = ROOT_CATALOG_INFO) -> tuple[list[str], list[str]]:
    """Run evaluate_pack() over every discovered pack. Returns (errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []
    for pack_name, target_docs in discover_packs(root_catalog_info):
        pack_errors, pack_warnings = evaluate_pack(pack_name, target_docs)
        errors.extend(pack_errors)
        warnings.extend(pack_warnings)
    return errors, warnings


def main() -> int:
    print("🔍 Validating Compass plugin/skill lifecycle ceiling...")
    print()

    errors, warnings = validate_all()

    for warning in warnings:
        print(f"  ⚠ {warning}")
    if warnings:
        print()

    if errors:
        print("❌ Lifecycle ceiling validation failed:")
        print()
        for error in errors:
            print(f"  • {error}")
        print()
        return 1

    print("✅ All packs respect the plugin lifecycle ceiling")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
