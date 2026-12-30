#!/usr/bin/env python3
"""Regression tests for skill references/ layout validation."""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = Path(__file__).resolve().parent


def _load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


compass = _load_module("validate_compass_manifests", "validate_compass_manifests.py")
docs_tree = _load_module("validate_docs_tree_links", "validate_docs_tree_links.py")
skill_links = _load_module("validate_skill_doc_links", "validate_skill_doc_links.py")
tier1 = _load_module("validate_skills_tier1", "validate_skills_tier1.py")
mcp_tools = _load_module("validate_mcp_tools", "validate_mcp_tools.py")


def _minimal_skill_md(name: str) -> str:
    return f"""---
name: {name}
description: Test skill for layout validation.
license: Apache-2.0
model: inherit
color: cyan
---

# /{name}

## Workflow

Read [target.md](references/target.md) before acting.
"""


class _RepoFixtureTestCase(unittest.TestCase):
    """Create plugin fixtures under the repo so compass checks can build rel paths."""

    fixture_root: Path

    def setUp(self) -> None:
        self.fixture_root = _REPO_ROOT / ".validate" / "layout-fixtures" / self.id().split(".")[-1]
        if self.fixture_root.exists():
            for path in sorted(self.fixture_root.rglob("*"), reverse=True):
                if path.is_file() or path.is_symlink():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
        self.fixture_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        if not self.fixture_root.exists():
            return
        for path in sorted(self.fixture_root.rglob("*"), reverse=True):
            if path.is_file() or path.is_symlink():
                path.unlink()
            elif path.is_dir():
                path.rmdir()
        self.fixture_root.rmdir()


class TestCompassSkillDocsLayout(_RepoFixtureTestCase):
    def test_leftover_docs_directory_flagged(self) -> None:
        skill_dir = self.fixture_root / "skills" / "demo-skill"
        (skill_dir / "docs").mkdir(parents=True)
        (skill_dir / "docs" / "stale.md").write_text("# stale\n", encoding="utf-8")

        errors: list[str] = []
        compass._check_skill_docs_layout(skill_dir, errors)

        self.assertTrue(errors)
        self.assertIn("docs", errors[0])

    def test_nested_references_references_flagged(self) -> None:
        skill_dir = self.fixture_root / "skills" / "demo-skill"
        nested = skill_dir / "references" / "references"
        nested.mkdir(parents=True)
        (nested / "nested.md").write_text("# nested\n", encoding="utf-8")

        errors: list[str] = []
        compass._check_skill_docs_layout(skill_dir, errors)

        self.assertTrue(errors)
        self.assertIn("references/references/", errors[0])

    def test_missing_shared_script_symlink_flagged(self) -> None:
        plugin_dir = self.fixture_root
        group_dir = plugin_dir / "scripts" / "demo-group"
        group_dir.mkdir(parents=True)
        (group_dir / "run.py").write_text("# run\n", encoding="utf-8")
        (group_dir / "config.yaml").write_text("key: value\n", encoding="utf-8")

        scripts_dir = plugin_dir / "skills" / "demo-skill" / "scripts"
        scripts_dir.mkdir(parents=True)
        os.symlink("../../../scripts/demo-group/run.py", scripts_dir / "run.py")

        errors: list[str] = []
        compass._check_skill_scripts_layout(
            plugin_dir.name, plugin_dir / "skills" / "demo-skill", errors
        )

        self.assertTrue(errors)
        self.assertIn("config.yaml", errors[0])

    def test_forbidden_plugin_scripts_path_in_skill_markdown_flagged(self) -> None:
        plugin_dir = self.fixture_root
        plugin = plugin_dir.name
        skill_dir = plugin_dir / "skills" / "demo-skill"
        group_dir = plugin_dir / "scripts" / "demo-group"
        group_dir.mkdir(parents=True)
        (group_dir / "run.py").write_text("# run\n", encoding="utf-8")

        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir(parents=True)
        os.symlink("../../../scripts/demo-group/run.py", scripts_dir / "run.py")

        refs = skill_dir / "references"
        refs.mkdir(parents=True)
        (refs / "guide.md").write_text(
            f"Run python3 {plugin}/scripts/demo-group/run.py\n",
            encoding="utf-8",
        )

        errors: list[str] = []
        compass._check_skill_scripts_layout(plugin, skill_dir, errors)

        self.assertTrue(errors)
        self.assertTrue(
            any(f"{plugin}/scripts/" in err and "authoring-repo" in err for err in errors),
            msg=f"expected plugin scripts path error, got: {errors}",
        )

    def test_shared_script_symlinks_complete_passes(self) -> None:
        plugin_dir = self.fixture_root
        plugin = plugin_dir.name
        skill_dir = plugin_dir / "skills" / "demo-skill"
        group_dir = plugin_dir / "scripts" / "demo-group"
        group_dir.mkdir(parents=True)
        (group_dir / "run.py").write_text("# run\n", encoding="utf-8")
        (group_dir / "config.yaml").write_text("key: value\n", encoding="utf-8")
        (group_dir / "test_extra.py").write_text("# test\n", encoding="utf-8")

        scripts_dir = skill_dir / "scripts"
        scripts_dir.mkdir(parents=True)
        os.symlink("../../../scripts/demo-group/run.py", scripts_dir / "run.py")
        os.symlink(
            "../../../scripts/demo-group/config.yaml", scripts_dir / "config.yaml"
        )

        refs = skill_dir / "references"
        refs.mkdir(parents=True)
        (refs / "guide.md").write_text(
            "Run `python3 scripts/run.py` and `oc apply -f scripts/config.yaml`.\n",
            encoding="utf-8",
        )

        errors: list[str] = []
        compass._check_skill_scripts_layout(plugin, skill_dir, errors)

        self.assertEqual(errors, [])

    def test_forbidden_docs_markdown_link_flagged(self) -> None:
        skill_dir = self.fixture_root / "skills" / "demo-skill"
        refs = skill_dir / "references"
        refs.mkdir(parents=True)
        (refs / "ok.md").write_text("# ok\n", encoding="utf-8")
        (skill_dir / "SKILL.md").write_text(
            "# Skill\n\nSee [stale](docs/stale.md).\n", encoding="utf-8"
        )

        errors: list[str] = []
        compass._check_skill_docs_layout(skill_dir, errors)

        self.assertTrue(errors)
        self.assertIn("docs/", errors[0])

    def test_tier1_rejects_docs_subdirectory(self) -> None:
        skill_dir = self.fixture_root / "demo-skill"
        skill_dir.mkdir(parents=True, exist_ok=True)
        (skill_dir / "docs").mkdir()
        skill_path = skill_dir / "SKILL.md"
        skill_path.write_text(_minimal_skill_md("demo-skill"), encoding="utf-8")

        result = tier1.validate_skill(skill_path)
        self.assertTrue(any("docs/" in err for err in result.errors))


class TestDocsTreeLinks(unittest.TestCase):
    def test_readme_docs_link_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "demo-plugin"
            (plugin / "skills" / "demo-skill").mkdir(parents=True)
            readme = plugin / "README.md"
            readme.write_text(
                "See [docs index](docs/INDEX.md) for navigation.\n", encoding="utf-8"
            )

            errors = docs_tree.validate_file(readme, plugin)
            self.assertTrue(errors)
            self.assertIn("docs/INDEX.md", errors[0])


class TestPluginChildRoster(unittest.TestCase):
    def test_prefers_skills_over_dependency_of(self) -> None:
        plugin_ref = "airesource:ai5-marketplace/demo-plugin"
        names, field = compass.plugin_child_skill_roster(
            {
                "skills": [
                    "airesource:ai5-marketplace/cluster-report",
                    "airesource:ai5-marketplace/demo-plugin",
                ],
                "dependencyOf": ["airesource:ai5-marketplace/stale-skill"],
            },
            plugin_ref,
        )
        self.assertEqual(field, "skills")
        self.assertEqual(names, {"cluster-report"})

    def test_includes_ref_is_the_roster(self) -> None:
        plugin_ref = "airesource:ai5-marketplace/demo-plugin"
        names, field = compass.plugin_child_skill_roster(
            {
                "includes": [
                    {"ref": "airesource:ai5-marketplace/cluster-report", "type": "skill"},
                    {"ref": "mcpserver:ai5-marketplace/x", "type": "mcpServer"},
                ],
                "dependencyOf": ["airesource:ai5-marketplace/stale-skill"],
            },
            plugin_ref,
        )
        self.assertEqual(field, "includes")
        self.assertEqual(names, {"cluster-report"})

    def test_includes_shape_rejected_when_not_accepted_by_compass(self) -> None:
        errors: list[str] = []
        compass.check_plugin_includes(
            "p.yaml",
            {
                "skills": ["airesource:ai5-marketplace/a"],
                "includes": [
                    {"entityRef": "airesource:ai5-marketplace/a", "type": "skill"},
                    {"ref": "mcpserver:ai5-marketplace/m", "type": "mcp-server"},
                ],
            },
            errors,
        )
        joined = "\n".join(errors)
        self.assertIn("mutually exclusive", joined)
        self.assertIn("`ref`", joined)
        self.assertIn("must be one of", joined)
        errors = []
        compass.check_plugin_includes(
            "p.yaml",
            {"includes": [{"ref": "mcpserver:ai5-marketplace/m", "type": "mcpServer"}]},
            errors,
        )
        self.assertEqual(errors, [])

    def test_falls_back_to_dependency_of(self) -> None:
        plugin_ref = "airesource:ai5-marketplace/demo-plugin"
        names, field = compass.plugin_child_skill_roster(
            {"dependencyOf": ["airesource:ai5-marketplace/cluster-report"]},
            plugin_ref,
        )
        self.assertEqual(field, "dependencyOf")
        self.assertEqual(names, {"cluster-report"})


class TestSystemEdge(unittest.TestCase):
    def test_spec_system_only_is_valid(self) -> None:
        errors: list[str] = []
        compass.check_system_edge("p.yaml", {"system": "default/agentic-plugins"}, errors)
        self.assertEqual(errors, [])

    def test_missing_spec_system_rejected(self) -> None:
        errors: list[str] = []
        compass.check_system_edge("p.yaml", {}, errors)
        self.assertTrue(any("spec.system" in e for e in errors))

    def test_redundant_depends_on_system_rejected_for_plugin(self) -> None:
        errors: list[str] = []
        compass.check_system_edge(
            "p-plugin.yaml",
            {
                "system": "default/agentic-plugins",
                "dependsOn": ["system:default/agentic-plugins"],
            },
            errors,
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("redundant dependsOn", errors[0])

    def test_mcp_requires_depends_on_system(self) -> None:
        errors: list[str] = []
        compass.check_system_edge(
            "mcps/x.yaml", {"system": "default/agentic-plugins"}, errors, is_mcp=True
        )
        self.assertEqual(len(errors), 1)
        self.assertIn("must declare dependsOn", errors[0])
        errors = []
        compass.check_system_edge(
            "mcps/x.yaml",
            {
                "system": "default/agentic-plugins",
                "dependsOn": ["system:default/agentic-plugins"],
            },
            errors,
            is_mcp=True,
        )
        self.assertEqual(errors, [])

    def test_system_dependency_of_rejected(self) -> None:
        errors: list[str] = []
        compass.check_system_manifest(
            "system.yaml", {"dependencyOf": ["mcpserver:ai5-marketplace/x"]}, errors
        )
        self.assertEqual(len(errors), 1)
        errors = []
        compass.check_system_manifest("system.yaml", {"owner": "g"}, errors)
        self.assertEqual(errors, [])


class TestMcpHostBuiltins(unittest.TestCase):
    def test_bash_is_ignored_as_host_builtin(self) -> None:
        self.assertIn("Bash", mcp_tools.HOST_BUILTIN_TOOLS)
        self.assertEqual(
            mcp_tools.mcp_declared_tools(["Bash", "pods_list", "Read"]),
            ["pods_list"],
        )


class TestSkillDocLinks(unittest.TestCase):
    def test_leftover_docs_markdown_link_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            skill_dir = Path(tmp) / "demo-plugin" / "skills" / "demo-skill"
            skill_dir.mkdir(parents=True)
            skill_md = skill_dir / "SKILL.md"
            skill_md.write_text(
                "# Skill\n\nSee [stale](docs/stale.md).\n",
                encoding="utf-8",
            )

            result = skill_links.ValidationResult(scanned_files=1)
            skill_links.validate_skill_file(skill_md, result)

            self.assertTrue(
                any("docs/" in err for err in result.errors),
                msg=f"expected leftover docs/ error, got: {result.errors}",
            )

    def test_symlink_chain_detected_without_premature_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plugin = Path(tmp) / "demo-plugin"
            skill_dir = plugin / "skills" / "demo-skill"
            refs = skill_dir / "references"
            refs.mkdir(parents=True)
            (refs / "leaf.md").write_text("# leaf\n", encoding="utf-8")
            os.symlink("mid.md", refs / "entry.md")
            os.symlink("leaf.md", refs / "mid.md")

            skill_md = skill_dir / "SKILL.md"
            skill_md.write_text(_minimal_skill_md("demo-skill"), encoding="utf-8")
            skill_md.write_text(
                skill_md.read_text(encoding="utf-8").replace(
                    "references/target.md", "references/entry.md"
                ),
                encoding="utf-8",
            )

            result = skill_links.ValidationResult(scanned_files=1)
            skill_links.validate_skill_file(skill_md, result)

            self.assertTrue(
                any("symlink chain" in err for err in result.errors),
                msg=f"expected symlink chain error, got: {result.errors}",
            )


if __name__ == "__main__":
    unittest.main()
