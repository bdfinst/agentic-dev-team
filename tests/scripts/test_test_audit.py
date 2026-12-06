"""Tests for scripts/test_audit.py: classify tests by the shape of their asserts.

Each test runs the audit as a subprocess over a fixture module under
tests/scripts/fixtures/test_audit/ (named sample_*.py so pytest never
collects them) and reads the JSON report from stdout.
"""

from __future__ import annotations

import json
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
