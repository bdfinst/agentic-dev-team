"""Tests for ``select_lenses.validation_roster`` — every lens the selector can return."""

from __future__ import annotations

import importlib.util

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

EXPECTED_ON_DEMAND = {
    "ai-provenance-review",
    "claude-setup-review",
    "refactor-opportunity-review",
    "sql-review",
    "token-efficiency-review",
}


def test_roster_is_exactly_the_lenses_the_selector_can_return():
    names = {name for name, _ in SL.validation_roster()}

    assert names == EXPECTED_LENSES, (
        f"plan reviewers and coordinators must stay out: {names & NOT_LENSES}"
    )


def test_roster_lists_each_lens_once_sorted_by_name():
    names = [name for name, _ in SL.validation_roster()]

    assert names == sorted(set(names))


def test_exactly_the_on_demand_lenses_are_tagged_on_demand_and_the_rest_default():
    tags = dict(SL.validation_roster())

    assert {name for name, tag in tags.items() if tag == "on-demand"} == (
        EXPECTED_ON_DEMAND
    )
    assert {tag for name, tag in tags.items() if name not in EXPECTED_ON_DEMAND} == {
        "default"
    }


def test_a_lens_file_that_is_unreadable_or_declares_no_scope_stays_default(tmp_path):
    manifest_governed = min(SL.MANIFEST_GOVERNED)
    (
        tmp_path / f"{manifest_governed}.md"
    ).mkdir()  # a directory cannot be read as a file
    undeclared = "naming-review"
    (tmp_path / f"{undeclared}.md").write_text(
        "---\nname: naming-review\n---\nNo scope line here.\n", encoding="utf-8"
    )
    on_demand = "sql-review"
    (tmp_path / f"{on_demand}.md").write_text(
        "---\nname: sql-review\n---\nScope: on-demand\n", encoding="utf-8"
    )

    tags = dict(SL.validation_roster(tmp_path))

    assert tags[manifest_governed] == "default"
    assert tags[undeclared] == "default"
    assert tags[on_demand] == "on-demand"
    assert set(tags) == EXPECTED_LENSES
    assert {name for name, tag in tags.items() if tag == "on-demand"} == {on_demand}
