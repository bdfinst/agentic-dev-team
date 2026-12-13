"""The model-parameter scan flags a literal tier in an Agent call.

One scan serves /build and /code-review: a copy of either skill with a literal
`model` value in place of the printed-tier placeholder must fail it.
"""

from __future__ import annotations

import pytest
from _tier_dispatch_scan import PLACEHOLDER, foreign_model_values

from _repo_root import REPO_ROOT

SKILLS_DIR = REPO_ROOT / "plugins" / "dev-team" / "skills"
DISPATCHING_SKILLS = ["build", "code-review"]
LITERAL_CALLS = [
    ("model: sonnet", "sonnet"),
    ("model: `opus`", "opus"),
    ('model="haiku"', "haiku"),
    ('"model": "opus"', "opus"),
]


@pytest.mark.parametrize("skill", DISPATCHING_SKILLS)
@pytest.mark.parametrize(("literal_call", "expected"), LITERAL_CALLS)
def test_skill_copy_with_a_literal_model_fails_the_scan(skill, literal_call, expected):
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert f"model: {PLACEHOLDER}" in text
    copy = text.replace(f"model: {PLACEHOLDER}", literal_call, 1)
    assert foreign_model_values(copy) == [expected]
