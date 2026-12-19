"""tests/scripts/test_tier_log.py — the dispatch key format and its parser."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib"))

import tier_log


@pytest.mark.parametrize(
    "key",
    [
        tier_log.DispatchKey("run-1", "software-engineer", 1),
        tier_log.DispatchKey("20261212T010203Z-ab12cd34", "finding-verifier", 12),
        tier_log.DispatchKey("run:with:colons", "agent", 3),
    ],
)
def test_a_formatted_key_parses_back_to_the_same_parts(
    key: tier_log.DispatchKey,
) -> None:
    assert tier_log.parse_dispatch_key(tier_log.format_dispatch_key(key)) == key


@pytest.mark.parametrize(
    "text",
    [
        "",
        "no-separator",
        "run:agent",
        "run:agent:0",
        "run:agent:x",
        ":agent:1",
        "run::1",
    ],
)
def test_text_that_is_not_a_key_does_not_parse(text: str) -> None:
    assert tier_log.parse_dispatch_key(text) is None
