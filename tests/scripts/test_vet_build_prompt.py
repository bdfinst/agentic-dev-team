"""vet's prompt builder and result merger (#2664 AC 5, 7, 8)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

VET_SCRIPTS = REPO_ROOT / "plugins" / "vet" / "scripts"
if str(VET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(VET_SCRIPTS))
import build_prompt as bp
import merge_results as mr
import select_cards as sc


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src" / "billing").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    (tmp_path / "REVIEW-CONTEXT.md").write_text("ROOT-CONTEXT\n")
    (tmp_path / "src" / "REVIEW-CONTEXT.md").write_text("SRC-CONTEXT\n")
    (tmp_path / "src" / "billing" / "REVIEW-CONTEXT.md").write_text("BILLING-CONTEXT\n")
    (tmp_path / "docs" / "REVIEW-CONTEXT.md").write_text("DOCS-CONTEXT\n")
    return tmp_path


def card_headings(prompt: str) -> list[str]:
    return [s for s in _sections(prompt) if s.endswith(" card")]


def _sections(prompt: str) -> list[str]:
    return [line for line in prompt.splitlines() if line.startswith("# ")]


def test_changed_code_prompt_holds_core_cards_index_and_change(project):
    prompt = bp.build(sc.CHANGED_CODE, ["src/app.test.ts"], set(), project)
    assert _sections(prompt) == [
        "# vet core",
        "# Cards for the changed-code partition",
        *[f"# {lens} card" for lens in ("concurrency-review", "correctness-review",
          "js-fp-review", "naming-review", "performance-review", "security-review",
          "spec-compliance-review", "structure-review", "test-review",
          "test-smell-review")],
        "# Section index",
        "# Project review context",
        "# Change",
    ]  # fmt: skip
    assert "`test-smells.md`: #" in prompt
    assert "- src/app.test.ts" in prompt


def test_partition_prompt_holds_only_its_own_cards(project):
    prompt = bp.build(sc.SYSTEM, ["src/app.py"], set(), project)
    cards = [s for s in _sections(prompt) if s.endswith(" card")]
    assert cards == ["# arch-review card", "# doc-review card", "# domain-review card"]
    assert "Glob" in prompt


def _write_three_cards_dir(tmp_path):
    cards = tmp_path / "cards"
    cards.mkdir()
    for lens in ("alpha", "beta", "gamma"):
        (cards / f"{lens}.md").write_text(
            f"# {lens} card\nLens: {lens}\nScope: always\nContext needs: full-file\n"
            f"References: none\n{'x' * 1200}\n"
        )
    return cards


def test_group_prompt_holds_only_that_groups_cards(project, tmp_path):
    cards = _write_three_cards_dir(tmp_path)
    budget = 700  # two ~320-token cards fit; the third starts group 2
    first = bp.build(
        sc.CHANGED_CODE, ["a.py"], set(), project, cards_dir=cards, group=(budget, 1)
    )
    second = bp.build(
        sc.CHANGED_CODE, ["a.py"], set(), project, cards_dir=cards, group=(budget, 2)
    )
    assert "# Change" in _sections(first)
    assert card_headings(first) + card_headings(second) == [
        "# alpha card",
        "# beta card",
        "# gamma card",
    ]
    assert len(card_headings(first)) == 2
    assert card_headings(second) == ["# gamma card"]


def test_group_past_the_last_yields_empty_prompt(project):
    assert (
        bp.build(sc.CHANGED_CODE, ["src/app.py"], set(), project, group=(100_000, 2))
        == ""
    )


def test_no_matching_card_yields_empty_prompt(project, tmp_path):
    cards = tmp_path / "cards"
    cards.mkdir()
    (cards / "tsx.md").write_text(
        "Lens: tsx\nScope:\n- **/*.tsx\nContext needs: full-file\nReferences: none\n"
    )
    assert bp.build(sc.CHANGED_CODE, ["a.py"], set(), project, cards_dir=cards) == ""


def test_review_context_applies_only_under_its_directory_root_first(project):
    prompt = bp.build(sc.CHANGED_CODE, ["src/billing/invoice.py"], set(), project)
    order = [
        prompt.index(t) for t in ("ROOT-CONTEXT", "SRC-CONTEXT", "BILLING-CONTEXT")
    ]
    assert order == sorted(order)
    assert "DOCS-CONTEXT" not in prompt


def test_review_context_from_sibling_directory_is_excluded(project):
    prompt = bp.build(sc.CHANGED_CODE, ["src/app.py"], set(), project)
    assert "SRC-CONTEXT" in prompt
    assert "BILLING-CONTEXT" not in prompt


def test_section_index_lists_anchors_of_selected_references_only():
    index = {
        "a.md": {"Intro": {"anchor": "intro", "summary": "x"}},
        "b.md": {"Other": {"anchor": "other", "summary": "y"}},
    }
    assert bp.section_index(["a"], index) == ["- `a.md`: #intro"]


def test_no_reference_file_is_loaded_whole(project):
    prompt = bp.build(sc.CHANGED_CODE, ["src/app.test.ts"], set(), project)
    for ref in (REPO_ROOT / "plugins/vet/knowledge/reference").glob("*.md"):
        long_lines = [line for line in ref.read_text().splitlines() if len(line) > 80]
        assert not any(line in prompt for line in long_lines), ref.name


def test_diff_is_attached_when_base_given(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git(
        "-c",
        "user.email=t@e.st",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "base",
    )
    (tmp_path / "app.py").write_text("print('changed-line')\n")
    git("add", "app.py")
    git("-c", "user.email=t@e.st", "-c", "user.name=t", "commit", "-q", "-m", "change")
    prompt = bp.build(sc.CHANGED_CODE, ["app.py"], {"app.py"}, tmp_path, base="HEAD~1")
    assert "+print('changed-line')" in prompt


def test_bad_base_raises_card_error(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    with pytest.raises(sc.CardError):
        bp.build(sc.CHANGED_CODE, ["app.py"], set(), tmp_path, base="no-such-ref")


def test_cli_exits_2_on_bad_base(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    proc = subprocess.run(
        [sys.executable, str(VET_SCRIPTS / "build_prompt.py"), "--partition",
         "changed-code", "--files", "a.py", "--root", str(tmp_path), "--base", "nope"],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip
    assert proc.returncode == 2
    assert "git diff failed" in proc.stderr


def test_merge_takes_worst_status_and_tags_partition():
    merged = mr.merge(
        {
            "changed-code": 'Result:\n{"status": "warn", "issues": [{"lens": "naming-review", "severity": "warning"}], "summary": "s"}',
            "system": '{"status": "pass", "issues": [], "summary": "ok"}',
        }
    )
    assert merged["status"] == "warn"
    assert merged["issues"] == [
        {"lens": "naming-review", "severity": "warning", "partition": "changed-code"}
    ]
    assert merged["summary"].startswith("warn: 0 error(s), 1 warning(s)")


def test_merge_fails_a_reviewer_with_no_parsable_result():
    merged = mr.merge(
        {
            "system": "I could not finish.",
            "changed-code": '{"status": "pass", "issues": []}',
        }
    )
    assert merged["status"] == "fail"
    assert merged["issues"][0]["partition"] == "system"
    assert merged["issues"][0]["severity"] == "error"


def test_merge_cli_reads_files_and_rejects_bad_args(tmp_path):
    result = tmp_path / "r.json"
    result.write_text('{"status": "fail", "issues": [{"severity": "error"}]}')
    script = str(VET_SCRIPTS / "merge_results.py")
    ok = subprocess.run(
        [sys.executable, script, f"system={result}"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0
    assert json.loads(ok.stdout)["status"] == "fail"
    bad = subprocess.run(
        [sys.executable, script, "no-equals"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2
