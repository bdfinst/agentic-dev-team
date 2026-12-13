"""tests/scripts/test_tier_contract.py — shared parsing of a task type."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"))

from tier_signals import contract


@pytest.mark.parametrize(
    ("task_type", "kind"),
    [
        ("software-engineer:build", "build"),
        ("software-engineer:test-writing", "test-writing"),
        ("ns:agent:code-review", "code-review"),
        ("no-separator", "no-separator"),
    ],
)
def test_task_kind_is_the_last_separated_part(task_type: str, kind: str) -> None:
    assert contract.task_kind(task_type) == kind
