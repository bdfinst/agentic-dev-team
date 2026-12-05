"""Tests for skills/refine-spec/scripts/detect_gherkin.py.

Covers which sources count as Gherkin (a `.feature` file, or a scenario
heading followed by a step), the command's output, and its one-line refusal of
a bad work directory.
"""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import detect_gherkin
import workdir


def _manifest(*sources: tuple[str, str]) -> dict:
    return {
        "slug_hint": "export",
        "rerun": "/refine-spec specs/export.md",
        "sources": [
            {
                "id": f"S{number}",
                "kind": kind,
                "label": label,
                "text_path": f"sources/S{number}.txt",
                "load": "none",
            }
            for number, (kind, label) in enumerate(sources, start=1)
        ],
    }


def _work_dir(tmp_path, *sources: tuple[str, str, str]):
    """A work directory from `(kind, label, text)` triples."""
    workdir.write_sources(
        tmp_path,
        _manifest(*[(kind, label) for kind, label, _ in sources]),
        {f"S{n}": text for n, (_, _, text) in enumerate(sources, start=1)},
    )
    return tmp_path


def _markdown(text: str) -> tuple[str, str, str]:
    return ("file", "specs/export.md", text)


SCENARIO_WITH_STEPS = (
    "Scenario: Transfer succeeds\n  Given an account\n  Then it works\n"
)


def test_a_feature_file_holds_gherkin_whatever_its_text(tmp_path):
    work_dir = _work_dir(tmp_path, ("file", "specs/pay.feature", "Feature: Pay\n"))

    assert detect_gherkin.detect(work_dir) == ["S1"]


@pytest.mark.parametrize("label", ["specs/PAY.FEATURE", "pay.Feature"])
def test_a_feature_extension_is_matched_ignoring_case(tmp_path, label):
    work_dir = _work_dir(tmp_path, ("file", label, "Feature: Pay\n"))

    assert detect_gherkin.detect(work_dir) == ["S1"]


@pytest.mark.parametrize("kind", ["inline", "issue"])
def test_only_a_file_source_counts_as_a_feature_file_by_its_label(tmp_path, kind):
    work_dir = _work_dir(tmp_path, (kind, "notes.feature", "Feature: Pay\n"))

    assert detect_gherkin.detect(work_dir) == []


@pytest.mark.parametrize(
    "text",
    [
        "# Spec\n\n```gherkin\n" + SCENARIO_WITH_STEPS + "```\n",
        "Rule: Refunds\n  Example: Refund within 5 days\n    Given an order\n",
        "Scenario: Transfer\n  # a comment\n  Given an account\n",
        "Scenario: Transfer\n\n  # a comment\n\n  # another\n  When it runs\n",
        "Scenario Outline: Transfer <n>\n  Given <n> accounts\n",
        "Scenario Template: Transfer\n  Then it works\n",
        "Scenario: Transfer\r\n  And an account\r\n",
        "Scenario: Transfer\n  But not twice\n",
        "Scenario: Transfer\n  * an account\n",
        "\tScenario: Transfer\n\tGiven an account\n",
        "Scenario: Transferó café\n  Given un compte\n",
        "Scenario: Given\nGiven an account\n",
        "Scenario: Transfer\nGiven",
    ],
)
def test_a_scenario_heading_followed_by_a_step_is_gherkin(tmp_path, text):
    assert detect_gherkin.detect(_work_dir(tmp_path, _markdown(text))) == ["S1"]


@pytest.mark.parametrize(
    "text",
    [
        "Run the Scenario: Transfer when ready, then ship.\nGiven the above.\n",
        "Scenario: Transfer\nThis scenario has no steps yet.\n",
        "Scenario: Transfer\n",
        "Scenario: Transfer",
        "Scenario: Transfer\n  # only a comment\n",
        "Scenario: Transfer\n  Givenness is a word\n",
        "Scenario: Transfer\n  *bold* text\n",
        "Scenario: Transfer\n  Thenceforth\n",
        "Scenarios: Transfer\n  Given an account\n",
        "Examples:\n  | a |\n  Given an account\n",
        "Background:\n  Given an account\n  When it runs\n",
        "Given an account\nWhen it runs\nThen it works\n",
        "Scenario: Transfer\n```\nGiven an account\n",
    ],
)
def test_text_without_a_scenario_heading_and_a_step_is_not_gherkin(tmp_path, text):
    assert detect_gherkin.detect(_work_dir(tmp_path, _markdown(text))) == []


def test_only_the_next_line_after_comments_and_blanks_decides(tmp_path):
    text = "Scenario: One\nprose line\nGiven an account\n"

    assert detect_gherkin.detect(_work_dir(tmp_path, _markdown(text))) == []


def test_a_second_scenario_can_rescue_a_source_whose_first_has_no_step(tmp_path):
    text = "Scenario: One\n\nScenario: Two\n  Given an account\n"

    assert detect_gherkin.detect(_work_dir(tmp_path, _markdown(text))) == ["S1"]


def test_sources_are_listed_in_manifest_order(tmp_path):
    work_dir = _work_dir(
        tmp_path,
        _markdown(SCENARIO_WITH_STEPS),
        _markdown("plain prose"),
        ("file", "specs/b.feature", "Feature: B\n"),
    )

    assert detect_gherkin.detect(work_dir) == ["S1", "S3"]


def test_a_very_long_line_is_checked_in_linear_time(tmp_path):
    text = "Scenario: " + "x" * 2_000_000 + "\n" + " " * 2_000_000 + "\n"

    assert detect_gherkin.detect(_work_dir(tmp_path, _markdown(text))) == []


def test_the_command_prints_one_id_per_line(tmp_path, capsys):
    work_dir = _work_dir(
        tmp_path, _markdown(SCENARIO_WITH_STEPS), _markdown("plain prose")
    )

    assert detect_gherkin.main(["--work-dir", str(work_dir)]) == 0
    assert capsys.readouterr().out == "S1\n"


def test_the_command_prints_nothing_when_no_source_holds_gherkin(tmp_path, capsys):
    work_dir = _work_dir(tmp_path, _markdown("plain prose"))

    assert detect_gherkin.main(["--work-dir", str(work_dir)]) == 0
    assert capsys.readouterr().out == ""


def test_a_missing_work_directory_file_is_a_one_line_exit_2(tmp_path, capsys):
    assert detect_gherkin.main(["--work-dir", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("sources.json in work directory ")
    assert err.count("\n") == 1


def test_a_source_whose_text_file_is_missing_is_a_one_line_exit_2(tmp_path, capsys):
    work_dir = _work_dir(tmp_path, _markdown("text"))
    (work_dir / "sources" / "S1.txt").unlink()

    assert detect_gherkin.main(["--work-dir", str(work_dir)]) == 2
    assert capsys.readouterr().err.count("\n") == 1
