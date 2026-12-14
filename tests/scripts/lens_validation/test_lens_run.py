"""Reading a lens run from an artifact: the run it records and the files and manifests that hold them."""

from __future__ import annotations

import json

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_artifacts import LENS
from lens_validation import lens_artifact, lens_run
from model_effort.errors import UsageError


class TestLoadLensRun:
    def test_a_run_reads_back_its_lens_cases_and_which_of_them_are_clean(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=2, clean=1)

        run = lens_run.read_lens_run(raw)

        assert run.lens == LENS
        assert run.run_id == "run-1"
        assert run.own_case_ids == {"f000", "f001", "c000"}
        assert run.clean_case_ids == {"c000"}

    def test_an_incomplete_run_is_refused_naming_its_run_id(self):
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, status="incomplete", run_id="run-9"
        )

        with pytest.raises(lens_run.IncompleteRunError, match="run-9"):
            lens_run.read_lens_run(raw)

    def test_an_artifact_that_is_not_a_lens_run_is_refused(self):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        del raw[lens_artifact.META_KEY]

        with pytest.raises(UsageError, match=lens_artifact.META_KEY):
            lens_run.read_lens_run(raw)

    @pytest.mark.parametrize(
        ("key", "bad"),
        [
            (lens_artifact.LENS_KEY, 7),
            (lens_artifact.LENS_KEY, None),
            (lens_artifact.LENS_CASES_KEY, "f000"),
            (lens_artifact.LENS_CASES_KEY, ["f000", 3]),
            (lens_artifact.LENS_CASES_KEY, None),
            ("cases", {"f000": 1}),
            ("trials_per_case", "three"),
            ("trials_per_case", 0),
            ("trials_per_case", True),
            ("grading_lenses", ["f000"]),
            ("grading_lenses", {"f000": 3}),
        ],
    )
    def test_a_meta_field_of_the_wrong_type_is_refused_naming_it(self, key, bad):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        raw[lens_artifact.META_KEY][key] = bad

        with pytest.raises(UsageError, match=key):
            lens_run.read_lens_run(raw)

    @pytest.mark.parametrize(
        "missing", ["lens", "lens_cases", "cases", "trials_per_case", "grading_lenses"]
    )
    def test_a_meta_without_a_field_is_refused_naming_it(self, missing):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        del raw[lens_artifact.META_KEY][missing]

        with pytest.raises(UsageError, match=missing):
            lens_run.read_lens_run(raw)

    def test_a_meta_that_is_not_an_object_is_refused(self):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        raw[lens_artifact.META_KEY] = ["lens"]

        with pytest.raises(UsageError, match=lens_artifact.META_KEY):
            lens_run.read_lens_run(raw)

    def test_a_file_with_a_bad_meta_is_refused_naming_its_path(self, tmp_path):
        path = tmp_path / "run.json"
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        raw[lens_artifact.META_KEY]["trials_per_case"] = "three"
        path.write_text(json.dumps(raw), encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)):
            lens_run.load_lens_run(path)

    def test_an_empty_file_is_refused_as_an_unwritten_placeholder_naming_its_path(
        self, tmp_path
    ):
        path = tmp_path / "run-killed-before-its-first-trial.json"
        path.write_text("", encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)) as refusal:
            lens_run.load_lens_run(path)

        assert "placeholder" in str(refusal.value)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("{not json", "JSON"),
            ("[]", "not a lens-validation artifact"),
        ],
    )
    def test_a_file_that_is_not_an_artifact_is_refused_naming_its_path(
        self, tmp_path, text, reason
    ):
        path = tmp_path / "broken.json"
        path.write_text(text, encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)) as refusal:
            lens_run.load_lens_run(path)

        assert reason in str(refusal.value)

    def test_an_incomplete_file_is_refused_naming_its_path(self, tmp_path):
        path = tmp_path / "half.json"
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, status="incomplete"
        )
        path.write_text(json.dumps(raw), encoding="utf-8")

        with pytest.raises(UsageError, match=str(path)):
            lens_run.load_lens_run(path)

    def test_a_file_is_read_into_a_run(self, tmp_path):
        path = tmp_path / "run.json"
        path.write_text(
            json.dumps(lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)),
            encoding="utf-8",
        )

        assert lens_run.load_lens_run(path).lens == LENS
