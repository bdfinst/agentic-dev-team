"""The README's fleet counts track the filesystem and no other doc states a total."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "plugins/dev-team/skills/code-review/scripts"))
import repo_invariants

# One non-review agent, one `-review` agent, one `plan-review-*` agent.
AGENT_STEMS = ["architect", "a-review", "plan-review-x"]
# (skill name, is_invocable)
SKILL_SPECS = [("s1", True), ("s2", False)]
MATCHING_README_TEXT = (
    "- **1 other agents** — a\n- **2 review agents** — b\n"
    "- **2 skills** — c, 1 of them user-invocable\n"
)
COUNT_FREE_DOCS = tuple(
    doc.removeprefix("docs/") for doc in repo_invariants._COUNT_FREE_DOCS
)


def _build_plugin_tree(
    tmp_path, readme=MATCHING_README_TEXT, with_count_free_docs=True
):
    root = tmp_path / "plugin"
    (root / "agents").mkdir(parents=True)
    for stem in AGENT_STEMS:
        (root / "agents" / f"{stem}.md").write_text("x")
    for name, is_invocable in SKILL_SPECS:
        skill_dir = root / "skills" / name
        skill_dir.mkdir(parents=True)
        flag = "user-invocable: true\n" if is_invocable else ""
        (skill_dir / "SKILL.md").write_text(f"---\nname: {name}\n{flag}---\n")
    (root / "README.md").write_text(readme)
    if with_count_free_docs:
        (root / "docs").mkdir()
        for doc in COUNT_FREE_DOCS:
            (root / "docs" / doc).write_text("no totals here\n")
    return root


def _run(root):
    return repo_invariants.check_doc_fleet_counts_match_filesystem(None, root)


def test_registered_in_checks():
    assert (
        repo_invariants.check_doc_fleet_counts_match_filesystem
        in repo_invariants.CHECKS
    )


def test_live_repo_counts_match_filesystem():
    findings = repo_invariants.check_doc_fleet_counts_match_filesystem()
    assert findings == [], findings


def test_matching_counts_pass(tmp_path):
    assert _run(_build_plugin_tree(tmp_path)) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "**1 other agents**",
            "**9 other agents**",
            "says 9 other agents; the filesystem has 1",
        ),
        (
            "**2 review agents**",
            "**9 review agents**",
            "says 9 review agents; the filesystem has 2",
        ),
        ("**2 skills**", "**9 skills**", "says 9 skills; the filesystem has 2"),
        (
            "1 of them user-invocable",
            "9 of them user-invocable",
            "says 9 user-invocable skills; the filesystem has 1",
        ),
    ],
)
def test_changed_readme_count_fails(tmp_path, old, new, expected):
    root = _build_plugin_tree(tmp_path, MATCHING_README_TEXT.replace(old, new))
    findings = _run(root)
    assert len(findings) == 1
    assert expected in findings[0]["message"]


def test_readme_without_a_count_fails(tmp_path):
    root = _build_plugin_tree(
        tmp_path, MATCHING_README_TEXT.replace("**2 review agents**", "review agents")
    )
    findings = _run(root)
    assert len(findings) == 1
    assert "states no count for review agents; expected 2" in findings[0]["message"]


def test_body_mention_of_user_invocable_is_not_counted(tmp_path):
    root = _build_plugin_tree(tmp_path)
    (root / "skills" / "s2" / "SKILL.md").write_text(
        "---\nname: s2\n---\nExample:\n```\nuser-invocable: true\n```\n"
    )
    assert _run(root) == []


@pytest.mark.parametrize(
    ("phrase", "matched"),
    [
        ("ten team agents", "ten team agents"),
        ("~20 agents", "~20 agents"),
        ("11 review agents", "11 review agents"),
        ("Ten other agents", "Ten other agents"),
        ("61 agents total", "61 agents"),
        ("five agents in a group", "five agents"),
    ],
)
def test_hard_coded_total_in_count_free_doc_fails(tmp_path, phrase, matched):
    root = _build_plugin_tree(tmp_path)
    (root / "docs" / "team-structure.md").write_text(f"routes to {phrase} today\n")
    findings = _run(root)
    assert len(findings) == 1
    assert findings[0]["file"].endswith("team-structure.md")
    assert f"`{matched}`" in findings[0]["message"]


@pytest.mark.parametrize(
    "prose",
    [
        "an agent loads on demand",
        "one agent per task",
        "agents total nothing here",
        "3 agentsmith",
        "all agents share one contract",
    ],
)
def test_prose_without_a_count_is_allowed(tmp_path, prose):
    root = _build_plugin_tree(tmp_path)
    (root / "docs" / "eval-running-guide.md").write_text(prose + "\n")
    assert _run(root) == []


def test_crlf_skill_frontmatter_is_user_invocable():
    # Called directly: `_read_text` normalizes newlines, so only a direct call
    # sees raw CRLF.
    crlf_text = "---\r\nname: s1\r\nuser-invocable: true\r\n---\r\n"
    assert repo_invariants._is_user_invocable(crlf_text)


def test_missing_count_free_doc_fails(tmp_path):
    root = _build_plugin_tree(tmp_path, with_count_free_docs=False)
    findings = _run(root)
    assert len(findings) == len(COUNT_FREE_DOCS)
    assert all("does not exist" in f["message"] for f in findings)
    for doc in COUNT_FREE_DOCS:
        assert sum(f["file"].endswith(doc) for f in findings) == 1
