"""The lens_roster_decide CLI: exit codes, output formats and the sections of the markdown report."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
from lens_artifacts import CORRECTNESS, GENERALIST
from lens_run import CLEAN_VERDICT, RACE_VERDICT, run_lens, stdout_of, stubbed
from lens_validation.decision_report import TABLE_HEADER
from lens_world import FINDING_CASES, LENS, finding_block, write_case

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "lens_roster_decide.py"
PASS, ERROR = lens_artifacts.PASS, lens_artifacts.ERROR


CLI_TIMEOUT_S = 60


def cli(*args: object) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        timeout=CLI_TIMEOUT_S,
    )


def decisions(result: subprocess.CompletedProcess) -> dict[str, tuple[str, str]]:
    """Each lens's `(decision, reason)` from a `--format json` run."""
    return {
        lens["lens"]: (lens["decision"], lens["reason"])
        for lens in json.loads(result.stdout)["lenses"]
    }


def table_row(report: str, lens: str = LENS) -> dict[str, str]:
    """The lens's metrics-table row of the markdown `report`, by column name."""
    [row] = [line for line in report.splitlines() if line.startswith(f"| {lens} ")]
    cells = [cell.strip() for cell in row.strip("|").split("|")]
    return dict(zip(TABLE_HEADER, cells, strict=True))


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
        result = cli("--runs", runs_dir(tmp_path, cut_lens_run()), "--format", "json")

        assert result.returncode == 0, result.stderr
        assert decisions(result) == {LENS: ("cut", "unique-catch upper bound below 5%")}

    def test_an_ambiguous_lens_exits_1_and_names_the_next_corpus_size(self, tmp_path):
        result = cli(
            "--runs", runs_dir(tmp_path, straddling_lens_run()), "--format", "json"
        )

        assert result.returncode == 1
        [lens] = json.loads(result.stdout)["lenses"]
        assert lens["decision"] == "ambiguous"
        assert lens["next_corpus_size"] == 160

    def test_an_ungradeable_case_exits_1_even_when_every_lens_is_decided(
        self, tmp_path
    ):
        raw = cut_lens_run(trials={(LENS, "f000"): (PASS, ERROR, ERROR)})

        result = cli("--runs", runs_dir(tmp_path, raw), "--format", "json")

        assert result.returncode == 1
        assert decisions(result)[LENS][0] == "cut"

    def test_runs_of_one_lens_with_different_trials_per_case_exit_2_naming_the_lens(
        self, tmp_path
    ):
        directory = runs_dir(
            tmp_path,
            cut_lens_run(run_id="three", trials_per_case=3),
            cut_lens_run(run_id="five", trials_per_case=5),
        )

        result = cli("--runs", directory)

        assert result.returncode == 2
        assert LENS in result.stderr
        assert "trials per case" in result.stderr
        assert result.stdout == ""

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

    def test_an_artifact_with_a_malformed_lens_block_exits_2_without_a_traceback(
        self, tmp_path
    ):
        raw = cut_lens_run()
        raw["lens_validation"]["trials_per_case"] = "three"
        directory = runs_dir(tmp_path, raw)

        result = cli("--runs", directory)

        assert result.returncode == 2
        assert str(directory / "run-0.json") in result.stderr
        assert "trials_per_case" in result.stderr
        assert "Traceback" not in result.stderr

    def test_an_empty_placeholder_exits_2_naming_it_as_an_unwritten_run(self, tmp_path):
        directory = runs_dir(tmp_path, cut_lens_run())
        placeholder = directory / "20261209T100000Z-killed.json"
        placeholder.write_text("", encoding="utf-8")

        result = cli("--runs", directory)

        assert result.returncode == 2
        assert str(placeholder) in result.stderr
        assert "placeholder" in result.stderr

    def test_an_empty_runs_directory_exits_2_naming_it(self, tmp_path):
        path = tmp_path / "nothing"
        path.mkdir()

        result = cli("--runs", path)

        assert result.returncode == 2
        assert str(path) in result.stderr

    def test_a_missing_runs_path_exits_2_naming_it(self, tmp_path):
        path = tmp_path / "nothing"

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

        row = table_row(self.report(tmp_path, raw))

        assert row == {
            "Lens": LENS,
            "Decision": "run-occasionally",
            "Reason": "false positives",
            "Corpus": "80 finding / 20 clean",
            "Unique catches": "20",
            "Unique catch rate": "25.0%",
            "95% interval": "16.8% to 35.5%",
            "Unique catch severities": "error 12, warning 8",
            "False-positive rate": "10.0%",
            "Stronger baseline false-positive rate": f"0.0% ({CORRECTNESS})",
            "Mean cost per dispatch": "$0.30",
            "Mean wall-clock per dispatch": "40 s",
            "Field-evidence share": "no data",
            "Harness errors": f"{CORRECTNESS} 0, {GENERALIST} 0, {LENS} 0",
            "Artifacts": "run-1",
        }

    def test_the_report_has_a_table_an_ungradeable_section_a_summary_and_the_glossary(
        self, tmp_path
    ):
        report = self.report(tmp_path, cut_lens_run())

        headings = [line for line in report.splitlines() if line.startswith("## ")]
        assert headings == ["## Metrics", "## Ungradeable cases", "## Glossary"]
        assert (
            "None." in report.split("## Ungradeable cases")[1].split("## Glossary")[0]
        )
        glossary = report.split("## Glossary")[1]
        terms = [
            line.split("|")[1].strip()
            for line in glossary.splitlines()
            if line.startswith("| ") and not line.startswith(("| Term", "| ---"))
        ]
        assert terms == [
            GENERALIST,
            CORRECTNESS,
            "Lens arm",
            "Caught",
            "Ungradeable",
            "Unique catch",
            "Stronger baseline",
            "Decisions",
            "Field evidence",
        ]

    def test_the_field_evidence_glossary_entry_says_categories_are_lens_names(
        self, tmp_path
    ):
        glossary = self.report(tmp_path, cut_lens_run()).split("## Glossary")[1]

        [entry] = [
            line for line in glossary.splitlines() if "| Field evidence |" in line
        ]
        assert "lens (agent) names" in entry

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
        assert f"{LENS} 1 match, 0 miss, 2 harness errors" in section

    def test_a_harness_error_is_counted_on_the_arm_that_had_it(self, tmp_path):
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, trials={(LENS, "f000"): (PASS, PASS, ERROR)}
        )

        row = table_row(self.report(tmp_path, raw))

        assert row["Harness errors"] == f"{CORRECTNESS} 0, {GENERALIST} 0, {LENS} 1"

    def test_the_field_evidence_column_says_no_data_without_evidence_and_the_share_with_it(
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

        without = table_row(self.report(tmp_path, raw))
        with_evidence = table_row(
            self.report(tmp_path, raw, extra=["--field-evidence", evidence])
        )

        assert (without["Decision"], without["Field-evidence share"]) == (
            "ambiguous",
            "no data",
        )
        assert (
            with_evidence["Decision"],
            with_evidence["Reason"],
            with_evidence["Field-evidence share"],
        ) == ("run-occasionally", "rare", "0.0%")

    def test_several_field_evidence_files_are_pooled(self, tmp_path):
        raw = straddling_lens_run(
            severities={lens_artifacts.finding_case(i): "error" for i in range(4)}
        )
        first, second = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
        first.write_text(json.dumps({"review_id": "r1", "categories": [LENS]}) + "\n")
        second.write_text(json.dumps({"review_id": "r2", "categories": []}) + "\n")

        row = table_row(
            self.report(
                tmp_path,
                raw,
                extra=["--field-evidence", first, "--field-evidence", second],
            )
        )

        assert row["Field-evidence share"] == "50.0%"

    def test_a_row_lists_every_artifact_it_used(self, tmp_path):
        earlier = cut_lens_run(run_id="run-early")
        later = cut_lens_run(run_id="run-late")

        row = table_row(self.report(tmp_path, earlier, later))

        assert row["Artifacts"] == "run-early, run-late"


class TestRunsInput:
    def test_a_manifest_names_the_artifacts_to_read_relative_to_itself(self, tmp_path):
        runs_dir(tmp_path, cut_lens_run(run_id="run-a"), cut_lens_run(run_id="run-b"))
        manifest = tmp_path / "manifest.txt"
        manifest.write_text(
            "# the runs to decide on\n\nruns/run-1.json\n", encoding="utf-8"
        )

        result = cli("--runs", manifest, "--format", "json")

        assert result.returncode == 0, result.stderr
        [lens] = json.loads(result.stdout)["lenses"]
        assert lens["artifacts"] == ["run-b"]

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

    def test_an_error_only_lens_with_a_unique_catch_and_a_low_field_share_runs_occasionally_as_rare(
        self, lens_world, tmp_path
    ):
        for stem in ("lost-update-c", "lost-update-d"):
            write_case(lens_world.root, stem, LENS, finding_block("race"))
        deps, _calls = stubbed(
            lens_world,
            lambda arm, stem, n: stdout_of(
                RACE_VERDICT
                if (arm, stem) == (LENS, FINDING_CASES[0])
                else CLEAN_VERDICT
            ),
        )
        assert run_lens(lens_world, deps, "--lens", LENS) == 0
        evidence = tmp_path / "field.jsonl"
        evidence.write_text(
            "\n".join(
                json.dumps({"review_id": f"r{i}", "categories": ["other"]})
                for i in range(10)
            )
        )

        result = cli(
            "--runs",
            lens_world.runs_dir,
            "--field-evidence",
            evidence,
            "--format",
            "json",
        )

        [lens] = json.loads(result.stdout)["lenses"]
        assert (lens["decision"], lens["reason"]) == ("run-occasionally", "rare")
        assert lens["unique_catch_severities"] == {"error": 1}
        assert lens["field_evidence_share"] == 0.0
        assert result.returncode == 0, result.stderr
