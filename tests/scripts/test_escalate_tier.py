"""tests/scripts/test_escalate_tier.py — tier ladder and signal contract."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

LIB = REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"
sys.path.insert(0, str(LIB))

import tier_ladder
from tier_signals import contract

HAIKU, SONNET, OPUS = tier_ladder.LADDER


@pytest.mark.parametrize(
    ("start", "expected"),
    [(HAIKU, SONNET), (SONNET, OPUS), (OPUS, OPUS)],
    ids=["haiku-to-sonnet", "sonnet-to-opus", "opus-capped"],
)
def test_raise_one_moves_one_step_and_caps_at_opus(start: str, expected: str) -> None:
    assert tier_ladder.raise_one(start) == expected


@pytest.mark.parametrize(
    ("start", "floor", "expected"),
    [
        (SONNET, OPUS, OPUS),
        (HAIKU, OPUS, OPUS),
        (OPUS, SONNET, OPUS),
        (SONNET, SONNET, SONNET),
    ],
    ids=["floor-above-start", "floor-jumps-two", "floor-below-start", "floor-equal"],
)
def test_floor_to_sets_a_tier_and_never_lowers(
    start: str, floor: str, expected: str
) -> None:
    assert tier_ladder.floor_to(start, floor) == expected


@pytest.mark.parametrize("operation", ["raise_one", "floor_to"])
def test_ladder_operations_reject_a_tier_off_the_ladder(operation: str) -> None:
    args = ("inherit", OPUS) if operation == "floor_to" else ("inherit",)
    with pytest.raises(ValueError):
        getattr(tier_ladder, operation)(*args)


@pytest.mark.parametrize(
    ("declared", "escalatable"),
    [
        (HAIKU, True),
        (SONNET, True),
        (OPUS, True),
        ("inherit", False),
        ("claude-opus-4-5", False),
        ("claude-sonnet-4-5-20250929", False),
    ],
)
def test_only_ladder_tiers_are_escalatable(declared: str, escalatable: bool) -> None:
    agent = f"---\nname: x\nmodel: {declared}\neffort: high\n---\nbody\n"
    model = tier_ladder.parse_agent_model(agent)
    assert (model.declared, model.escalatable) == (declared, escalatable)


@pytest.mark.parametrize("quoted", ['"sonnet"', "'sonnet'"])
def test_parse_agent_model_unquotes_the_value(quoted: str) -> None:
    agent = f"---\nmodel: {quoted}\n---\n"
    assert tier_ladder.parse_agent_model(agent).declared == SONNET


@pytest.mark.parametrize(
    "agent",
    [
        "no frontmatter\nmodel: sonnet\n",
        "---\nname: x\n---\nmodel: sonnet\n",
        "---\nname: x\nmodel:\n---\n",
        "",
    ],
    ids=["no-frontmatter", "model-in-body-only", "empty-model", "empty-file"],
)
def test_parse_agent_model_rejects_a_file_without_a_declared_model(agent: str) -> None:
    with pytest.raises(ValueError):
        tier_ladder.parse_agent_model(agent)


def test_every_shipped_agent_declares_a_parsable_model() -> None:
    agents = sorted((REPO_ROOT / "plugins" / "dev-team" / "agents").glob("*.md"))
    assert agents
    for path in agents:
        model = tier_ladder.parse_agent_model(path.read_text(encoding="utf-8"))
        assert model.escalatable, path.name


@pytest.mark.parametrize(
    "overrides",
    [{"kind": "bogus"}, {"base": "bogus"}],
    ids=["unknown-kind", "unknown-base"],
)
def test_result_rejects_a_kind_or_base_outside_the_contract(overrides: dict) -> None:
    fields = {
        "id": "s",
        "kind": contract.KIND_STEP,
        "base": contract.BASE_START,
        "tier": None,
        "evidence": "e",
    }
    with pytest.raises(ValueError):
        contract.Result(**{**fields, **overrides})


@pytest.mark.parametrize("kind", contract.KINDS)
@pytest.mark.parametrize("base", contract.BASES)
def test_result_accepts_every_kind_and_base_the_contract_names(
    kind: str, base: str
) -> None:
    result = contract.Result(id="s", kind=kind, base=base, tier=None, evidence="e")
    assert (result.kind, result.base) == (kind, base)
