"""No tracked file outside history references the removed /autoship workflow (ADR 0045)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"),
)

import repo_invariants

_STALE = "run the " + "auto" + "ship skill\n"
_MARKER = Path(".claude-plugin") / "marketplace.json"


def _fake_repo(monkeypatch, tmp_path, files, *, marketplace=True):
    files = dict(files)
    if marketplace:
        files[str(_MARKER)] = "{}\n"
    for rel, text in files.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(repo_invariants, "_tracked_files", lambda: sorted(files))


def _flagged(monkeypatch, tmp_path, files):
    _fake_repo(monkeypatch, tmp_path, files)
    return [f["file"] for f in repo_invariants.check_no_autoship_refs()]


def test_check_is_registered():
    assert repo_invariants.check_no_autoship_refs in repo_invariants.CHECKS


def test_real_repo_is_clean():
    assert repo_invariants.check_no_autoship_refs() == []


def test_a_stale_reference_is_flagged(monkeypatch, tmp_path):
    _fake_repo(monkeypatch, tmp_path, {"docs/guide.md": _STALE})
    findings = repo_invariants.check_no_autoship_refs()
    assert [(f["invariant"], f["file"]) for f in findings] == [
        ("no-autoship-refs", "docs/guide.md")
    ]


def test_match_is_case_insensitive(monkeypatch, tmp_path):
    files = {"a.md": "Auto" + "ship\n", "b.md": "AUTO" + "SHIP_X\n"}
    assert _flagged(monkeypatch, tmp_path, files) == ["a.md", "b.md"]


@pytest.mark.parametrize(
    "rel",
    [
        "docs/adr/0041-anything.md",
        "plugins/dev-team/CHANGELOG.md",
        "plugins/other/CHANGELOG.md",
        ".claude/metrics/config-changelog.jsonl",
        ".dev-team-reports/baselines/benefit-pbt-mutants-killed.json",
    ],
)
def test_history_files_are_exempt(monkeypatch, tmp_path, rel):
    assert _flagged(monkeypatch, tmp_path, {rel: _STALE}) == []


def test_outside_the_marketplace_checkout_nothing_is_flagged(monkeypatch, tmp_path):
    _fake_repo(monkeypatch, tmp_path, {"docs/guide.md": _STALE}, marketplace=False)
    assert repo_invariants.check_no_autoship_refs() == []


def test_a_filename_containing_the_name_is_flagged(monkeypatch, tmp_path):
    rel = "scripts/" + "auto" + "ship_queue.py"
    assert _flagged(monkeypatch, tmp_path, {rel: "print('x')\n"}) == [rel]


def test_unlistable_git_state_is_a_finding_not_a_pass(monkeypatch, tmp_path):
    _fake_repo(monkeypatch, tmp_path, {})
    monkeypatch.setattr(repo_invariants, "_tracked_files", lambda: None)
    findings = repo_invariants.check_no_autoship_refs()
    assert [f["invariant"] for f in findings] == ["no-autoship-refs"]
