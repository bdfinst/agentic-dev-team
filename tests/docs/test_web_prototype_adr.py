"""The web-prototype ADR records the entry-point decision and its v1 limits (#2557)."""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

ADR_DIR = REPO_ROOT / "docs" / "adr"


def _adr_path():
    matches = sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-web-prototype-skill.md"))
    assert len(matches) == 1, f"expected one web-prototype ADR, found {matches}"
    return matches[0]


def _section(name: str) -> str:
    text = _adr_path().read_text(encoding="utf-8")
    match = re.search(
        rf"^## {name}\n\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE
    )
    assert match, f"no {name} section"
    return match.group(1)


def test_status_is_accepted():
    assert _section("Status").strip() == "Accepted"


def test_decision_states_the_three_design_rules():
    decision = _section("Decision")
    assert (
        "`proto/*` branch" in decision and "never runs the Task Size Gate" in decision
    )
    assert "Prototype code is never merged" in decision
    assert re.search(r"own git worktree", decision)


def test_decision_states_the_three_v1_limits():
    decision = _section("Decision")
    assert "v1 is POSIX only" in decision
    assert "push guard is best effort" in decision
    assert "thresholds" in decision and "uncalibrated" in decision


def test_index_lists_the_adr_with_its_title_and_file():
    path = _adr_path()
    title = re.match(r"# (\d+)\. (.+)", path.read_text(encoding="utf-8"))
    assert title, "ADR has no numbered title"
    number, name = title.groups()
    assert path.name.startswith(f"{int(number):04d}-")
    index = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    assert f"* [{number}. {name}]({path.name})" in index
