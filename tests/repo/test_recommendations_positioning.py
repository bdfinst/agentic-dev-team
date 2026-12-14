"""The shipped skills cite the experiment line's canonical docs.

`docs/experiments/RECOMMENDATIONS.md` is canonical for /specs and /code-review;
/plan cites the folded-in Experiment 01 report; and no file outside the
experiments archive cites the retired consolidated report.
"""

from __future__ import annotations

import re
import subprocess

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"

PLAN_SKILL = (PLUGIN_ROOT / "skills" / "plan" / "SKILL.md").read_text()
SPECS_SKILL = (PLUGIN_ROOT / "skills" / "specs" / "SKILL.md").read_text()
CODE_REVIEW_SKILL = (PLUGIN_ROOT / "skills" / "code-review" / "SKILL.md").read_text()


def _assert_cites(text: str, doc: str) -> None:
    """`text` cites the repo file `doc` by path, and that file exists."""
    assert doc in re.findall(r"docs/experiments/[\w.-]+\.md", text)
    assert (REPO_ROOT / doc).is_file()


class TestPlanCitesTheFoldedInExperimentReport:
    def test_plan_cites_experiment_01_final_results(self) -> None:
        _assert_cites(PLAN_SKILL, "docs/experiments/01-final-results.md")

    def test_no_file_outside_the_experiments_archive_cites_the_retired_report(
        self,
    ) -> None:
        tracked = subprocess.run(
            ["git", "ls-files"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        offenders = []
        for rel in tracked:
            if rel.startswith("docs/experiments/"):
                continue  # the experiments docs are the historical record
            if rel == "tests/repo/test_recommendations_positioning.py":
                continue  # this sensor names the retired report on purpose
            path = REPO_ROOT / rel
            try:
                content = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if "tdd-vs-test-after-consolidated-report" in content:
                offenders.append(rel)
        assert offenders == [], (
            f"retired report referenced outside docs/experiments/: {offenders}"
        )


class TestSpecsCitesTheSynthesis:
    def test_cites_the_recommendations_synthesis(self) -> None:
        _assert_cites(SPECS_SKILL, "docs/experiments/RECOMMENDATIONS.md")


class TestCodeReviewCitesTheSynthesis:
    def test_skill_cites_the_recommendations_synthesis(self) -> None:
        _assert_cites(CODE_REVIEW_SKILL, "docs/experiments/RECOMMENDATIONS.md")
