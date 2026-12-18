"""tests/scripts/test_agent_frontmatter.py — the one reader of an agent's `model:`."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
sys.path.insert(0, str(PLUGIN / "scripts" / "lib"))
sys.path.insert(0, str(PLUGIN / "scripts"))

import agent_frontmatter
import tier_ladder
import verify_tier

AGENT = "---\nname: x\nmodel: {model}\neffort: high\n---\nbody\n"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (AGENT.format(model="opus"), "opus"),
        (AGENT.format(model='"opus"'), "opus"),
        (AGENT.format(model="'fable'"), "fable"),
        ("---\nname: x\n---\nmodel: opus\n", None),
        ("---\nname: x\nmodel:\n---\n", None),
        ("---\nname: x\nmeta:\n  model: opus\n---\n", None),
        ("model: opus\n", None),
        ("", None),
    ],
    ids=[
        "plain",
        "double-quoted",
        "single-quoted-fable",
        "body-only",
        "empty-value",
        "nested-key",
        "no-frontmatter",
        "empty-file",
    ],
)
def test_read_model(text: str, expected: str | None) -> None:
    assert agent_frontmatter.read_model(text) == expected


@pytest.mark.parametrize("model", ["haiku", "sonnet", "opus", "fable", "inherit"])
def test_both_callers_accept_every_valid_model_name(model: str) -> None:
    text = AGENT.format(model=model)
    assert tier_ladder.parse_agent_model(text).declared == model
    assert verify_tier.resolve(text)["model"] == model


def test_both_callers_read_a_quoted_model_the_same_way() -> None:
    text = AGENT.format(model='"opus"')
    assert tier_ladder.parse_agent_model(text).declared == "opus"
    assert verify_tier.resolve(text)["model"] == "opus"


def test_a_nested_model_key_is_no_agent_model_for_either_caller() -> None:
    text = "---\nname: x\nmeta:\n  model: opus\n---\nbody\n"
    with pytest.raises(ValueError):
        tier_ladder.parse_agent_model(text)
    assert verify_tier.resolve(text)["model"] == "inherit"


def test_a_fable_agent_cannot_be_escalated() -> None:
    assert not tier_ladder.parse_agent_model(AGENT.format(model="fable")).escalatable
