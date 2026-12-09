"""Reading a lens run from an artifact: the run it records and the files and manifests that hold them."""

from __future__ import annotations

import json

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_validation import lens_artifact, lens_run
from model_effort.errors import UsageError

LENS = "concurrency-review"


class TestLoadLensRun:
    def test_a_run_reads_back_its_lens_cases_and_which_of_them_are_clean(self):
        raw = lens_artifacts.corpus_run(LENS, {LENS: {0}}, findings=2, clean=1)

        run = lens_run.read_lens_run(raw)

        assert run.lens == LENS
        assert run.run_id == "run-1"
        assert run.own_cases == {"f000", "f001", "c000"}
        assert run.clean_cases == {"c000"}

    def test_an_incomplete_run_is_refused_naming_its_run_id(self):
        raw = lens_artifacts.corpus_run(
            LENS, {}, findings=1, clean=0, status="incomplete", run_id="run-9"
        )

        with pytest.raises(lens_run.IncompleteRunError, match="run-9"):
            lens_run.read_lens_run(raw)

    def test_an_artifact_that_is_not_a_lens_run_is_refused(self):
        raw = lens_artifacts.corpus_run(LENS, {}, findings=1, clean=0)
        del raw[lens_artifact.META_KEY]

        with pytest.raises(KeyError, match=lens_artifact.META_KEY):
            lens_run.read_lens_run(raw)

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
