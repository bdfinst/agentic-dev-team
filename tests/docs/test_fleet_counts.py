"""The README's fleet counts track the filesystem and no other doc states a total."""

from __future__ import annotations

import sys

from _repo_root import REPO_ROOT

SCRIPTS = REPO_ROOT / "plugins/dev-team/skills/code-review/scripts"
sys.path.insert(0, str(SCRIPTS))
import repo_invariants


def _plugin(tmp_path, agents, skills, readme):
    root = tmp_path / "plugin"
    (root / "agents").mkdir(parents=True)
    for name in agents:
        (root / "agents" / f"{name}.md").write_text("x")
    for name, invocable in skills:
        d = root / "skills" / name
        d.mkdir(parents=True)
        flag = "user-invocable: true\n" if invocable else ""
        (d / "SKILL.md").write_text(f"---\nname: {name}\n{flag}---\n")
    (root / "README.md").write_text(readme)
    return root


README = (
    "- **1 team agents** — a\n- **2 review agents** — b\n"
    "- **2 skills** — c, 1 of them user-invocable\n"
)
AGENTS = ["architect", "a-review", "plan-review-x"]
SKILLS = [("s1", True), ("s2", False)]


def test_repo_counts_match_filesystem():
    assert repo_invariants.check_doc_fleet_counts_match_filesystem() == []


def test_matching_counts_pass(tmp_path):
    root = _plugin(tmp_path, AGENTS, SKILLS, README)
    assert repo_invariants.check_doc_fleet_counts_match_filesystem(None, root) == []


def test_changed_count_fails(tmp_path):
    root = _plugin(tmp_path, AGENTS, SKILLS, README.replace("**2 skills**", "**3 skills**"))
    findings = repo_invariants.check_doc_fleet_counts_match_filesystem(None, root)
    assert len(findings) == 1
    assert "says 3 skills; the filesystem has 2" in findings[0]["message"]


def test_hard_coded_total_in_other_doc_fails(tmp_path):
    root = _plugin(tmp_path, AGENTS, SKILLS, README)
    (root / "docs").mkdir()
    (root / "docs" / "team-structure.md").write_text("routes to ten team agents\n")
    findings = repo_invariants.check_doc_fleet_counts_match_filesystem(None, root)
    assert any("ten team agents" in f["message"] for f in findings)
