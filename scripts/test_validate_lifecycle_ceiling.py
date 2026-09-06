"""
Unit tests for scripts/validate_lifecycle_ceiling.py.

Fixtures build plugin/skill AiResource docs as plain dicts -- evaluate_pack()
is a pure function over already-parsed docs, so no filesystem/tmp_path
scaffolding is needed for the ceiling-rule matrix.

Table this file implements: see
AIDocs/plans/compass-lifecycle-ceiling-validation.md (marketplace-dev repo)
#2.a "Unit tests (M5)".
"""

from __future__ import annotations

import pytest

from validate_lifecycle_ceiling import (
    DEFAULT_LIFECYCLE,
    discover_packs,
    evaluate_pack,
    validate_all,
)

PACK_NAME = "test-pack"


def _plugin(lifecycle: str | None = "beta") -> dict:
    spec = {"type": "plugin"}
    if lifecycle is not None:
        spec["lifecycle"] = lifecycle
    return {"kind": "AiResource", "metadata": {"name": PACK_NAME}, "spec": spec}


def _skill(name: str, lifecycle: str | None) -> dict:
    spec = {"type": "skill"}
    if lifecycle is not None:
        spec["lifecycle"] = lifecycle
    return {"kind": "AiResource", "metadata": {"name": name}, "spec": spec}


@pytest.mark.parametrize(
    "plugin_lifecycle, skill_lifecycle",
    [
        ("beta", "beta"),
        ("beta", "development"),
        ("production", "beta"),
        ("production", "development"),
        ("development", "development"),
    ],
)
def test_skill_at_or_below_plugin_passes(plugin_lifecycle, skill_lifecycle):
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin(plugin_lifecycle), _skill("s1", skill_lifecycle)])
    assert errors == []
    assert warnings == []


def test_skill_above_plugin_fails():
    """The production bug this validator exists to catch: plugin development + skill beta."""
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("development"), _skill("s1", "beta")])
    assert errors == [f"{PACK_NAME}: skill s1 lifecycle=beta exceeds plugin lifecycle=development"]
    assert warnings == []


def test_missing_plugin_lifecycle_defaults_to_development():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin(None), _skill("s1", "beta")])
    assert errors == [f"{PACK_NAME}: skill s1 lifecycle=beta exceeds plugin lifecycle={DEFAULT_LIFECYCLE}"]
    assert warnings == []


def test_missing_skill_lifecycle_defaults_to_development_and_passes():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("beta"), _skill("s1", None)])
    assert errors == []
    assert warnings == []


def test_deprecated_skill_ignored_alongside_active_beta_skill():
    errors, warnings = evaluate_pack(
        PACK_NAME,
        [_plugin("beta"), _skill("active", "beta"), _skill("retired", "deprecated")],
    )
    assert errors == []
    assert warnings == []


def test_deprecated_skill_ignored_even_if_it_would_exceed_plugin():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("production"), _skill("retired", "deprecated")])
    assert errors == []
    assert warnings == []


def test_deprecated_plugin_skips_entire_pack():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("deprecated"), _skill("s1", "beta")])
    assert errors == []
    assert warnings == []


def test_missing_plugin_target_warns_and_does_not_error():
    errors, warnings = evaluate_pack(PACK_NAME, [_skill("s1", "beta")])
    assert errors == []
    assert warnings == [f"{PACK_NAME}: no plugin AiResource target found (pack not in Compass plugin model)"]


def test_unknown_plugin_lifecycle_is_an_error():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("unknown-value"), _skill("s1", "beta")])
    assert errors == [f"{PACK_NAME}: plugin lifecycle 'unknown-value' is not a recognized value"]
    assert warnings == []


def test_unknown_skill_lifecycle_is_an_error():
    errors, warnings = evaluate_pack(PACK_NAME, [_plugin("beta"), _skill("s1", "unknown-value")])
    assert errors == [f"{PACK_NAME}: skill s1 lifecycle 'unknown-value' is not a recognized value"]
    assert warnings == []


class TestRealRepoTree:
    """Integration check: the actual repo tree (post data-fix) must pass clean."""

    def test_current_tree_has_no_ceiling_violations(self):
        errors, _warnings = validate_all()
        assert errors == []

    def test_current_tree_discovers_all_four_registered_packs(self):
        pack_names = {name for name, _target_docs in discover_packs()}
        assert {"ocp-admin", "rh-basic", "rh-sre", "rh-virt"}.issubset(pack_names)
