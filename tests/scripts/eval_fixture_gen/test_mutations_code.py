"""Code-defect mutations turn a clean code seed into a labelled lens case.

Each test builds its own clean seed under `tmp_path` and registers a profile for it
for the test's duration, so the real corpus and the real seed registry stay untouched.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from _code_mutation_corpus import (
    LENS,
    NO_SITE_SOURCE,
    SEED,
    SEED_FILE,
    SEED_SOURCE,
    build_corpus,
    run_cli,
    run_generator,
    snapshot,
)
from eval_fixture_gen_lib.mutations_code.comparison import LT_TO_LE, lt_to_le_targets

from _repo_root import REPO_ROOT

SITE_COUNT = len(lt_to_le_targets(SEED_FILE, SEED_SOURCE))


@pytest.mark.parametrize(
    ("index", "seed_line", "mutant_line"),
    [
        (1, "    return used < capacity", "    return used <= capacity"),
        (2, "    return 0 < port <= 65535", "    return 0 <= port <= 65535"),
    ],
)
def test_a_mutant_is_the_seed_with_only_the_chosen_site_changed(
    corpus: Path, index: int, seed_line: str, mutant_line: str
):
    fixture_dir, _ = run_generator(corpus, index)

    mutant = (fixture_dir / SEED_FILE).read_text(encoding="utf-8")
    assert mutant == SEED_SOURCE.replace(seed_line, mutant_line, 1)


def test_a_code_mutation_writes_one_fixture_and_one_labelled_entry(corpus: Path):
    fixtures, expected = corpus / "fixtures", corpus / "expected"
    seed_dir, seed_file = fixtures / SEED, expected / f"{SEED}.json"

    fixture_dir, expected_file = run_generator(corpus, 1)

    assert [p for p in fixtures.iterdir() if p != seed_dir] == [fixture_dir]
    assert [p for p in expected.iterdir() if p != seed_file] == [expected_file]
    assert fixture_dir.name == f"{SEED}-{LT_TO_LE}-1"
    assert expected_file.name == f"{fixture_dir.name}.json"


def test_the_written_entry_labels_the_planted_defect(corpus: Path):
    fixture_dir, expected_file = run_generator(corpus, 1)

    entry = json.loads(expected_file.read_text(encoding="utf-8"))

    block = entry["agents"][LENS]
    assert entry["fixture"] == fixture_dir.name
    assert entry["applicableAgents"] == [LENS]
    assert block["expectedFindingIds"] == [
        {
            "id": "lt-to-le-slots-line-6",
            "anyOf": [
                "<=",
                "off-by-one",
                "boundary",
                "inclusive",
                "less than or equal",
            ],
            "severityAnyOf": ["error", "warning"],
        }
    ]
    assert block["maxFindings"] == 2
    assert block["_calibration"]["generator"] == "scripts/eval_fixture_gen.py"
    assert block["_calibration"]["mutation"] == f"{LT_TO_LE}:1"
    assert block["_calibration"]["seed"] == SEED


def test_each_site_gets_its_own_finding_id():
    targets = lt_to_le_targets(SEED_FILE, SEED_SOURCE)

    assert len({target.finding_id for target in targets}) == len(targets) == 2


def test_the_generator_cli_offers_the_code_mutation():
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "eval_fixture_gen.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    choices = re.search(r"--mutation \{([^}]*)\}", result.stdout)
    assert result.returncode == 0
    assert choices is not None
    assert LT_TO_LE in choices.group(1).split(",")


def test_generating_the_same_case_twice_gives_identical_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    first = build_corpus(tmp_path / "first", monkeypatch, SEED_SOURCE)
    second = build_corpus(tmp_path / "second", monkeypatch, SEED_SOURCE)

    run_generator(first, 2)
    run_generator(second, 2)

    stem = f"{SEED}-{LT_TO_LE}-2"
    assert snapshot(first) == snapshot(second)
    assert f"expected/{stem}.json" in snapshot(first)
    assert f"fixtures/{stem}/{SEED_FILE}" in snapshot(first)


def test_a_seed_with_no_site_exits_1_names_what_it_found_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
):
    corpus = build_corpus(tmp_path, monkeypatch, NO_SITE_SOURCE)
    before = snapshot(corpus)

    code = run_cli(corpus, 1)

    stderr = capsys.readouterr().err
    assert code == 1
    for fragment in (SEED, LT_TO_LE, "0 found"):
        assert fragment in stderr
    assert snapshot(corpus) == before


def test_a_site_number_past_the_last_site_exits_1_and_writes_nothing(
    corpus: Path, capsys: pytest.CaptureFixture
):
    before = snapshot(corpus)

    code = run_cli(corpus, SITE_COUNT + 1)

    stderr = capsys.readouterr().err
    assert code == 1
    for fragment in (SEED, LT_TO_LE, f"the fixture has {SITE_COUNT}"):
        assert fragment in stderr
    assert snapshot(corpus) == before


def test_a_seed_that_changed_after_its_profile_was_built_exits_1_with_the_site_count(
    corpus: Path, capsys: pytest.CaptureFixture
):
    (corpus / "fixtures" / SEED / SEED_FILE).write_text(
        NO_SITE_SOURCE, encoding="utf-8"
    )
    before = snapshot(corpus)

    code = run_cli(corpus, 1)

    stderr = capsys.readouterr().err
    assert code == 1
    assert "found 0 site(s)" in stderr
    assert snapshot(corpus) == before
