"""Tests for ``select_lenses.validation_roster`` — every lens the selector can return."""

from __future__ import annotations

import importlib.util

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_SCRIPT = _PLUGIN / "scripts" / "select_lenses.py"


def _load():
    spec = importlib.util.spec_from_file_location("select_lenses", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SL = _load()

EXPECTED_LENSES = {
    "a11y-review",
    "ai-provenance-review",
    "angular-reactivity-review",
    "arch-review",
    "claude-setup-review",
    "component-architecture-review",
    "concurrency-review",
    "correctness-review",
    "doc-review",
    "domain-review",
    "js-fp-review",
    "naming-review",
    "performance-review",
    "react-reactivity-review",
    "refactor-opportunity-review",
    "security-review",
    "spec-compliance-review",
    "sql-review",
    "structure-review",
    "test-review",
    "test-smell-review",
    "token-efficiency-review",
    "vue-reactivity-review",
}

NOT_LENSES = {
    "spec-reviewer",
    "quality-reviewer",
    "plan-review-acceptance",
    "plan-review-design",
    "plan-review-parallelization",
    "plan-review-strategic",
    "plan-review-ux",
}


def test_roster_is_exactly_the_lenses_the_selector_can_return():
    names = {name for name, _ in SL.validation_roster()}

    assert names == EXPECTED_LENSES


def test_roster_lists_each_lens_once_sorted_by_name():
    names = [name for name, _ in SL.validation_roster()]

    assert names == sorted(set(names))


def test_plan_reviewers_and_coordinators_are_absent():
    names = {name for name, _ in SL.validation_roster()}

    assert names.isdisjoint(NOT_LENSES)


@pytest.mark.parametrize("name,tag", SL.validation_roster())
def test_tag_follows_the_agents_own_scope_declaration(name, tag):
    scope = SL.parse_scope((_PLUGIN / "agents" / f"{name}.md").read_text("utf-8"))

    assert tag == ("on-demand" if scope == "on-demand" else "default")


def test_both_tags_occur():
    tags = {tag for _, tag in SL.validation_roster()}

    assert tags == {"default", "on-demand"}
