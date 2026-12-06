"""Tests for scripts/test_audit.py: classify tests by the shape of their asserts.

Each test runs the audit as a subprocess over a fixture module under
tests/scripts/fixtures/test_audit/ (named sample_*.py so pytest never
collects them) and reads the JSON report from stdout.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "test_audit.py"
FIXTURES = REPO_ROOT / "tests" / "scripts" / "fixtures" / "test_audit"
SUBPROCESS_TIMEOUT_SECONDS = 60


def run_audit(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def classes_by_name(*args: str) -> dict[str, str]:
    result = run_audit(*args)
    assert result.returncode == 0, result.stderr
    return {t["name"]: t["class"] for t in json.loads(result.stdout)["tests"]}


@pytest.mark.parametrize(
    "test_name",
    [
        "test_phrase_is_in_skill_text",
        "test_phrase_is_not_in_skill_text",
        "test_formatted_name_is_in_skill_text",
        "test_phrase_matches_regex_in_skill_text",
        "test_phrase_is_absent_by_negated_regex_search",
        "test_both_phrases_are_in_skill_text",
        "test_regex_match_is_not_none",
    ],
)
def test_presence_check_on_directly_read_markdown_is_a_prose_pin(test_name):
    classes = classes_by_name("--glob", str(FIXTURES / "sample_prose.py"))
    assert classes[test_name] == "prose-pin"


def test_count_prints_the_number_of_audited_tests():
    result = run_audit("--glob", str(FIXTURES / "sample_prose.py"), "--count")
    assert result.stdout == "7\n"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_phrase_is_in_text_from_helper",
        "test_phrase_is_in_text_from_renamed_helper",
        "test_phrase_is_in_text_from_fixture",
    ],
)
def test_presence_check_on_text_from_a_loader_helper_is_a_prose_pin(test_name):
    classes = classes_by_name("--glob", str(FIXTURES / "sample_helper.py"))
    assert classes[test_name] == "prose-pin"


def test_one_parsed_field_assert_makes_the_test_a_behavior_test():
    classes = classes_by_name("--glob", str(FIXTURES / "sample_near_miss.py"))
    assert classes == {
        "test_name_label_is_in_text": "prose-pin",
        "test_parsed_frontmatter_name_equals_plan": "behavior",
    }


LOADER_MODULE = """
from pathlib import Path


def load_guide():
    return Path("docs/guide.md").read_text(encoding="utf-8")
"""

TEST_USING_LOADER = """
def test_phrase_is_in_guide():
    assert "phrase" in load_guide()
"""


@pytest.mark.parametrize(
    ("helper_name", "import_line"),
    [
        ("conftest.py", ""),
        ("guide_helpers.py", "from guide_helpers import load_guide\n"),
    ],
)
def test_loader_defined_in_conftest_or_sibling_helpers_is_recognised(
    tmp_path, helper_name, import_line
):
    (tmp_path / helper_name).write_text(LOADER_MODULE, encoding="utf-8")
    (tmp_path / "test_guide.py").write_text(
        import_line + TEST_USING_LOADER, encoding="utf-8"
    )
    assert classes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_guide": "prose-pin"
    }


def test_seeded_skill_doc_helper_loader_is_recognised(tmp_path):
    (tmp_path / "test_arch.py").write_text(
        "import skill_doc_helpers\n\n\n"
        "def test_phrase_is_in_full_text():\n"
        "    assert 'phrase' in skill_doc_helpers.cd_test_architecture_full_text()\n",
        encoding="utf-8",
    )
    assert classes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_full_text": "prose-pin"
    }


def test_fixture_directories_are_not_audited_when_walking_a_parent(tmp_path):
    for fixtures_dir in ("fixtures/a", "fixtures/b", "fixtures/c"):
        target = tmp_path / fixtures_dir
        target.mkdir(parents=True)
        (target / "test_x.py").write_text(
            "def test_x():\n    assert 1\n", encoding="utf-8"
        )
    (tmp_path / "test_real.py").write_text(
        "def test_real():\n    assert 1\n", encoding="utf-8"
    )
    result = run_audit("--dir", str(tmp_path))
    assert [t["name"] for t in json.loads(result.stdout)["tests"]] == ["test_real"]


def test_a_syntax_error_exits_2_and_names_the_file(tmp_path):
    # Written at run time: a committed broken file fails the repo's ruff hook.
    broken = tmp_path / "sample_broken.py"
    broken.write_text("def test_never_closes(:\n    assert 1\n", encoding="utf-8")
    result = run_audit("--glob", str(broken))
    assert (result.returncode, "sample_broken.py" in result.stderr, result.stdout) == (
        2,
        True,
        "",
    )


@pytest.mark.parametrize(
    ("test_name", "expected_class"),
    [
        ("test_function_is_callable", "trivial-assert"),
        ("test_value_is_not_none", "trivial-assert"),
        ("test_value_is_instance_of_one_of_two_types", "trivial-assert"),
        ("test_every_assert_is_trivial", "trivial-assert"),
        ("test_instance_check_then_equality", "behavior"),
        ("test_callable_inside_a_raises_block", "behavior"),
        ("test_not_none_with_a_mock_assert_call", "behavior"),
        ("test_not_none_with_an_assert_helper_call", "behavior"),
    ],
)
def test_assert_shape_decides_trivial_assert_or_behavior(test_name, expected_class):
    classes = classes_by_name("--glob", str(FIXTURES / "sample_trivial.py"))
    assert classes[test_name] == expected_class


REPEATED_GLOB = str(FIXTURES / "rep_*" / "sample_rep.py")
REPEATED_NAME = "test_phrase_is_in_skill_text"


def audited_tests(*args: str) -> list[dict]:
    result = run_audit(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["tests"]


def test_prose_pin_repeated_in_three_modules_is_listed_once_per_module_and_flagged():
    rows = [
        t for t in audited_tests("--glob", REPEATED_GLOB) if t["name"] == REPEATED_NAME
    ]
    assert [(t["class"], t["repeated_name"]) for t in rows] == [("prose-pin", True)] * 3


def test_name_in_exactly_two_modules_is_not_repeated():
    rows = audited_tests("--glob", REPEATED_GLOB)
    two_module_name = "test_name_that_repeats_in_only_two_modules"
    assert [t["repeated_name"] for t in rows if t["name"] == two_module_name] == [
        False,
        False,
    ]


def test_prose_pin_outranks_trivial_assert_when_both_match():
    classes = {t["name"]: t["class"] for t in audited_tests("--glob", REPEATED_GLOB)}
    assert classes["test_phrase_search_is_not_none"] == "prose-pin"


def write_allowlist(tmp_path, entries) -> str:
    path = tmp_path / "allowlist.json"
    path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return str(path)


def test_allowlisted_repeated_name_stays_flagged_as_repeated(tmp_path):
    allowlist = write_allowlist(
        tmp_path, [{"name": REPEATED_NAME, "reason": "one pin per rep module"}]
    )
    rows = audited_tests("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    assert [t["repeated_name"] for t in rows if t["name"] == REPEATED_NAME] == [
        True
    ] * 3


GLOB_ENTRY = {"name": "test_phrase_*", "reason": "all of them"}
NO_REASON_ENTRY = {"name": REPEATED_NAME, "reason": ""}
STALE_ENTRY = {"name": "test_matches_nothing", "reason": "left over"}


@pytest.mark.parametrize("entry", [GLOB_ENTRY, NO_REASON_ENTRY, STALE_ENTRY])
def test_a_loose_allowlist_entry_exits_2_and_names_the_entry(tmp_path, entry):
    allowlist = write_allowlist(tmp_path, [entry])
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    assert (result.returncode, entry["name"] in result.stderr, result.stdout) == (
        2,
        True,
        "",
    )


def test_every_bad_entry_is_named_in_one_run(tmp_path):
    entries = [GLOB_ENTRY, NO_REASON_ENTRY, STALE_ENTRY]
    allowlist = write_allowlist(tmp_path, entries)
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    named = [e["name"] for e in entries if e["name"] in result.stderr]
    assert (result.returncode, named) == (2, [e["name"] for e in entries])


def test_a_glob_or_empty_reason_is_rejected_on_a_subset_run(tmp_path):
    subset = tmp_path / "subset"
    subset.mkdir()
    (subset / "test_one.py").write_text("def test_one():\n    assert 1 == 1\n")
    allowlist = write_allowlist(tmp_path, [GLOB_ENTRY])
    result = run_audit("--dir", str(subset), "--allowlist", allowlist)
    assert (result.returncode, GLOB_ENTRY["name"] in result.stderr) == (2, True)


def test_a_subset_run_ignores_an_entry_for_a_name_repeated_outside_it(tmp_path):
    for module in ("a", "b", "c"):
        outside = tmp_path / "outside" / module
        outside.mkdir(parents=True)
        (outside / "test_dup.py").write_text("def test_dup():\n    assert 1 == 1\n")
    subset = tmp_path / "subset"
    subset.mkdir()
    (subset / "test_one.py").write_text("def test_one():\n    assert 1 == 1\n")
    allowlist = write_allowlist(
        tmp_path, [{"name": "test_dup", "reason": "per module"}]
    )
    result = run_audit("--dir", str(subset), "--allowlist", allowlist)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize(
    "contents",
    ["not json", '{"entries": "x"}', "[]", '{"entries": [{"name": "t"}]}'],
)
def test_a_malformed_allowlist_exits_2_and_names_the_file(tmp_path, contents):
    allowlist = tmp_path / "allowlist.json"
    allowlist.write_text(contents, encoding="utf-8")
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", str(allowlist))
    assert (result.returncode, "allowlist.json" in result.stderr) == (2, True)


def test_a_missing_allowlist_exits_2_and_names_the_file(tmp_path):
    result = run_audit(
        "--glob", REPEATED_GLOB, "--allowlist", str(tmp_path / "absent.json")
    )
    assert (result.returncode, "absent.json" in result.stderr) == (2, True)


def test_the_shipped_allowlist_passes_validation_on_a_full_scope_run():
    result = run_audit("--glob", str(FIXTURES / "sample_trivial.py"), "--count")
    assert (result.returncode, result.stderr) == (0, "")


def marker_rows(*args: str) -> dict[str, tuple[bool, str | None]]:
    return {t["name"]: (t["marked"], t["marker_error"]) for t in audited_tests(*args)}


@pytest.mark.parametrize(
    ("test_name", "marked"),
    [
        ("test_marker_above_the_def", True),
        ("test_marker_above_the_decorator", True),
        ("test_marker_with_no_category", False),
        ("test_marker_with_an_unknown_category", False),
        ("test_marker_with_an_empty_detail", False),
        ("test_marker_separated_from_the_def_by_a_blank_line", False),
        ("test_no_marker", False),
    ],
)
def test_contract_pin_marker_marks_only_a_valid_category_with_detail_above_the_def(
    test_name, marked
):
    rows = marker_rows("--glob", str(FIXTURES / "sample_marked.py"))
    assert rows[test_name][0] is marked


@pytest.mark.parametrize(
    ("test_name", "error_fragment"),
    [
        ("test_marker_with_no_category", "category"),
        ("test_marker_with_an_unknown_category", "important"),
        ("test_marker_with_an_empty_detail", "detail"),
    ],
)
def test_a_rejected_marker_names_the_reason_in_marker_error(test_name, error_fragment):
    rows = marker_rows("--glob", str(FIXTURES / "sample_marked.py"))
    assert error_fragment in rows[test_name][1]


def test_a_valid_marker_or_no_marker_leaves_marker_error_empty():
    rows = marker_rows("--glob", str(FIXTURES / "sample_marked.py"))
    assert [rows[n][1] for n in ("test_marker_above_the_def", "test_no_marker")] == [
        None,
        None,
    ]


MARKED_TEST_TEMPLATE = """from pathlib import Path


# contract-pin: fix:{sha}
def test_guard_is_in_skill_text():
    text = Path("SKILL.md").read_text(encoding="utf-8")
    assert "guard" in text
"""


@pytest.fixture
def no_inherited_git_env(monkeypatch):
    """Hooks export GIT_DIR and friends; they would redirect the temp repo's git."""
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(key)


def git(repo, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "commit.gpgsign=false", *args],
        check=True,
        capture_output=True,
        text=True,
        cwd=repo,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )
    return result.stdout.strip()


def commit(repo, subject: str) -> str:
    git(repo, "commit", "--allow-empty", "-m", subject)
    return git(repo, "rev-parse", "HEAD")


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "audit@example.com")
    git(repo, "config", "user.name", "Audit")
    return repo


def audit_marked_test(repo, sha: str) -> dict:
    test_file = repo / "test_marked_by_sha.py"
    test_file.write_text(MARKED_TEST_TEMPLATE.format(sha=sha), encoding="utf-8")
    (row,) = audited_tests("--glob", str(test_file))
    return row


@pytest.mark.parametrize(
    ("subject", "marked"),
    [
        ("fix: guard branch", True),
        ("fix(ship)!: guard", True),
        ("feat: add guard", False),
    ],
)
def test_fix_marker_is_valid_only_for_a_fix_subject_on_origin_main(
    tmp_path, no_inherited_git_env, subject, marked
):
    repo = make_repo(tmp_path)
    commit(repo, "chore: base")
    sha = commit(repo, subject)
    tip = commit(repo, "chore: later work")
    git(repo, "update-ref", "refs/remotes/origin/main", tip)
    assert audit_marked_test(repo, sha)["marked"] is marked


def test_fix_marker_for_a_commit_that_does_not_exist_is_unmarked_and_names_the_sha(
    tmp_path, no_inherited_git_env
):
    repo = make_repo(tmp_path)
    tip = commit(repo, "chore: base")
    git(repo, "update-ref", "refs/remotes/origin/main", tip)
    row = audit_marked_test(repo, "0123456789abcdef")
    assert (row["marked"], "0123456789abcdef" in row["marker_error"]) == (False, True)


def test_fix_marker_for_a_commit_only_on_a_side_branch_is_unmarked_and_names_the_sha(
    tmp_path, no_inherited_git_env
):
    repo = make_repo(tmp_path)
    base = commit(repo, "chore: base")
    git(repo, "update-ref", "refs/remotes/origin/main", base)
    git(repo, "checkout", "-q", "-b", "side")
    sha = commit(repo, "fix: only on the side branch")
    row = audit_marked_test(repo, sha)
    assert (row["marked"], sha in row["marker_error"]) == (False, True)


def test_fix_marker_with_a_non_hex_sha_is_unmarked_and_names_the_sha(tmp_path):
    row = audit_marked_test(tmp_path, "--output=x")
    assert (row["marked"], "--output=x" in row["marker_error"]) == (False, True)


def test_fix_marker_without_an_origin_main_ref_is_unmarked_and_names_the_sha(
    tmp_path, no_inherited_git_env
):
    repo = make_repo(tmp_path)
    sha = commit(repo, "fix: guard branch")
    row = audit_marked_test(repo, sha)
    assert (row["marked"], sha in row["marker_error"]) == (False, True)
