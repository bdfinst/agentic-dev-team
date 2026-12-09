"""The lens_roster_decide CLI: exit codes, output formats and the sections of the markdown report."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_run import run_lens, stubbed
from lens_world import LENS

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "lens_roster_decide.py"
GENERALIST, CORRECTNESS = "B-generalist", "B-correctness"
PASS, ERROR = lens_artifacts.PASS, lens_artifacts.ERROR


def cli(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


def runs_dir(tmp_path: Path, *raws: dict) -> Path:
    directory = tmp_path / "runs"
    directory.mkdir(exist_ok=True)
    for number, raw in enumerate(raws):
        (directory / f"run-{number}.json").write_text(json.dumps(raw), encoding="utf-8")
    return directory


def cut_lens_run(**options) -> dict:
    """A lens with no unique catch in 80 finding cases and 20 clean ones."""
    return lens_artifacts.corpus_run(LENS, caught={}, **options)


def straddling_lens_run(**options) -> dict:
    """A lens with 4 unique catches in 80 cases: its interval straddles 5%."""
    return lens_artifacts.corpus_run(LENS, caught={LENS: range(4)}, **options)


class TestExitCodes:
    def test_every_lens_decided_exits_0(self, tmp_path):
        result = cli("--runs", runs_dir(tmp_path, cut_lens_run()))

        assert result.returncode == 0, result.stderr
        assert "| cut |" in result.stdout

    def test_an_ambiguous_lens_exits_1_and_names_the_next_corpus_size(self, tmp_path):
        result = cli("--runs", runs_dir(tmp_path, straddling_lens_run()))

        assert result.returncode == 1
        assert "ambiguous" in result.stdout
        assert "160" in result.stdout

    def test_an_ungradeable_case_exits_1_even_when_every_lens_is_decided(
        self, tmp_path
    ):
        raw = cut_lens_run(trials={(LENS, "f000"): (PASS, ERROR, ERROR)})

        result = cli("--runs", runs_dir(tmp_path, raw))

        assert result.returncode == 1
        assert "| cut |" in result.stdout

    def test_an_artifact_that_is_not_valid_json_exits_2_naming_its_path(self, tmp_path):
        directory = runs_dir(tmp_path)
        broken = directory / "broken.json"
        broken.write_text("{not json", encoding="utf-8")

        result = cli("--runs", directory)

        assert result.returncode == 2
        assert str(broken) in result.stderr
        assert result.stdout == ""

    def test_an_incomplete_artifact_exits_2_naming_its_path_and_run_id(self, tmp_path):
        directory = runs_dir(
            tmp_path, cut_lens_run(status="incomplete", run_id="run-half")
        )

        result = cli("--runs", directory)

        assert result.returncode == 2
        assert str(directory / "run-0.json") in result.stderr
        assert "run-half" in result.stderr

    @pytest.mark.parametrize("make", ["empty-dir", "missing-path"])
    def test_a_runs_path_with_no_artifact_exits_2(self, tmp_path, make):
        path = tmp_path / "nothing"
        if make == "empty-dir":
            path.mkdir()

        result = cli("--runs", path)

        assert result.returncode == 2
        assert str(path) in result.stderr

    def test_a_field_evidence_line_that_is_not_a_review_exits_2_naming_file_and_line(
        self, tmp_path
    ):
        evidence = tmp_path / "field.jsonl"
        evidence.write_text('{"review_id": "r1", "categories": []}\nnot json\n')

        result = cli(
            "--runs", runs_dir(tmp_path, cut_lens_run()), "--field-evidence", evidence
        )

        assert result.returncode == 2
        assert str(evidence) in result.stderr
        assert "line 2" in result.stderr

    def test_a_missing_field_evidence_file_exits_2_naming_it(self, tmp_path):
        evidence = tmp_path / "absent.jsonl"

        result = cli(
            "--runs", runs_dir(tmp_path, cut_lens_run()), "--field-evidence", evidence
        )

        assert result.returncode == 2
        assert str(evidence) in result.stderr


class TestMarkdownReport:
    def report(self, tmp_path, *raws, extra=()) -> str:
        return cli("--runs", runs_dir(tmp_path, *raws), *extra).stdout

    def test_the_metrics_table_row_shows_the_lenss_numbers(self, tmp_path):
        severities = {
            lens_artifacts.finding_case(i): "error" if i < 12 else "warning"
            for i in range(20)
        }
        raw = lens_artifacts.corpus_run(
            LENS, {LENS: range(20)}, flagged={LENS: {0, 1}}, severities=severities
        )

        report = self.report(tmp_path, raw)

        [row] = [line for line in report.splitlines() if line.startswith(f"| {LENS} ")]
        cells = [cell.strip() for cell in row.strip("|").split("|")]
        assert "run-occasionally" in cells
        assert "80 finding / 20 clean" in cells
        assert "20" in cells
        assert "25.0%" in cells
        assert "16.8% to 35.5%" in cells
        assert "error 12, warning 8" in cells
        assert "10.0%" in cells
        assert "$0.30" in cells
        assert "40 s" in cells
        assert "run-1" in cells

    def test_the_report_has_a_table_an_ungradeable_section_a_summary_and_the_glossary(
        self, tmp_path
    ):
        report = self.report(tmp_path, cut_lens_run())

        headings = [line for line in report.splitlines() if line.startswith("## ")]
        assert headings == ["## Metrics", "## Ungradeable cases", "## Glossary"]
        assert (
            "None." in report.split("## Ungradeable cases")[1].split("## Glossary")[0]
        )
        for term in (
            "B-generalist",
            "B-correctness",
            "Lens arm",
            "Caught",
            "Ungradeable",
            "Unique catch",
            "Stronger baseline",
            "Decisions",
        ):
            assert f"| {term} |" in report.split("## Glossary")[1]

    def test_the_summary_line_counts_each_decision_and_the_ungradeable_cases(
        self, tmp_path
    ):
        report = self.report(
            tmp_path,
            cut_lens_run(trials={(LENS, "f000"): (PASS, ERROR, ERROR)}),
            lens_artifacts.corpus_run("test-review", caught={}),
        )

        summary = [line for line in report.splitlines() if line.startswith("Summary:")]
        assert summary == [
            (
                "Summary: 2 lenses: 0 keep, 2 cut, 0 run-occasionally, 0 ambiguous; "
                "1 ungradeable case."
            )
        ]

    def test_an_ungradeable_case_is_listed_with_its_trial_counts_per_arm(
        self, tmp_path
    ):
        raw = cut_lens_run(trials={(LENS, "f000"): (PASS, ERROR, ERROR)})

        section = (
            self.report(tmp_path, raw)
            .split("## Ungradeable cases")[1]
            .split("## Glossary")[0]
        )

        assert f"| {LENS} | f000 |" in section
        assert f"{LENS} 1 match, 0 miss, 2 harness error" in section

    def test_a_harness_error_is_counted_on_the_arm_that_had_it(self, tmp_path):
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, trials={(LENS, "f000"): (PASS, PASS, ERROR)}
        )

        report = self.report(tmp_path, raw)

        assert f"{LENS} 1" in report
        assert f"{GENERALIST} 0" in report

    def test_the_rarity_column_says_no_data_without_field_evidence_and_the_share_with_it(
        self, tmp_path
    ):
        raw = straddling_lens_run(
            severities={lens_artifacts.finding_case(i): "error" for i in range(4)}
        )
        evidence = tmp_path / "field.jsonl"
        evidence.write_text(
            "\n".join(
                json.dumps({"review_id": f"r{i}", "categories": ["other"]})
                for i in range(10)
            )
        )

        without = self.report(tmp_path, raw)
        with_evidence = self.report(tmp_path, raw, extra=["--field-evidence", evidence])

        assert "no data" in without
        assert "| ambiguous |" in without
        assert "0.0%" in with_evidence
        assert "| run-occasionally | rare |" in with_evidence

    def test_several_field_evidence_files_are_pooled(self, tmp_path):
        raw = straddling_lens_run(
            severities={lens_artifacts.finding_case(i): "error" for i in range(4)}
        )
        first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
        first.write_text(json.dumps({"review_id": "r1", "categories": [LENS]}) + "\n")
        second.write_text(json.dumps({"review_id": "r2", "categories": []}) + "\n")

        report = self.report(
            tmp_path, raw, extra=["--field-evidence", first, "--field-evidence", second]
        )

        assert "50.0%" in report

    def test_a_row_lists_every_artifact_it_used(self, tmp_path):
        earlier = cut_lens_run(run_id="run-early")
        later = cut_lens_run(run_id="run-late")

        report = self.report(tmp_path, earlier, later)

        [row] = [line for line in report.splitlines() if line.startswith(f"| {LENS} ")]
        assert "run-early, run-late" in row


class TestRunsInput:
    def test_a_manifest_names_the_artifacts_to_read_relative_to_itself(self, tmp_path):
        directory = runs_dir(
            tmp_path, cut_lens_run(run_id="run-a"), cut_lens_run(run_id="run-b")
        )
        manifest = tmp_path / "manifest.txt"
        manifest.write_text(
            "# the runs to decide on\n\nruns/run-1.json\n", encoding="utf-8"
        )

        result = cli("--runs", manifest)

        assert result.returncode == 0, result.stderr
        assert "run-b" in result.stdout
        assert "run-a" not in result.stdout
        assert directory.is_dir()

    def test_a_manifest_naming_a_missing_artifact_exits_2_naming_it(self, tmp_path):
        manifest = tmp_path / "manifest.txt"
        manifest.write_text("runs/gone.json\n", encoding="utf-8")

        result = cli("--runs", manifest)

        assert result.returncode == 2
        assert str(tmp_path / "runs" / "gone.json") in result.stderr


class TestJsonFormat:
    def test_the_json_report_carries_each_lens_row_the_ungradeable_cases_and_the_summary(
        self, tmp_path
    ):
        raw = cut_lens_run(trials={(LENS, "f000"): (PASS, ERROR, ERROR)})

        result = cli("--runs", runs_dir(tmp_path, raw), "--format", "json")

        report = json.loads(result.stdout)
        [lens] = report["lenses"]
        assert lens["lens"] == LENS
        assert lens["decision"] == "cut"
        assert lens["artifacts"] == ["run-1"]
        assert lens["finding_cases"] == 79
        assert lens["unique_catches"] == 0
        assert lens["field_evidence_share"] is None
        [case] = report["ungradeable"]
        assert (case["lens"], case["case"]) == (LENS, "f000")
        assert case["trials"][LENS] == {"matches": 1, "misses": 0, "harness_errors": 2}
        assert report["summary"] == {
            "lenses": 1,
            "keep": 0,
            "cut": 1,
            "run-occasionally": 0,
            "ambiguous": 0,
            "ungradeable": 1,
        }


class TestAgainstARealRun:
    def test_an_artifact_the_harness_wrote_is_read_back(self, lens_world):
        deps, _calls = stubbed(lens_world)
        assert run_lens(lens_world, deps, "--lens", LENS) == 0

        result = cli("--runs", lens_world.runs_dir, "--format", "json")

        report = json.loads(result.stdout)
        [lens] = report["lenses"]
        assert lens["lens"] == LENS
        assert lens["finding_cases"] == 2
        assert lens["clean_cases"] == 1
        assert lens["unique_catches"] == 0, "every arm finds the planted defect"
        assert report["ungradeable"] == []
