"""Code-defect mutations turn a clean code seed into a labelled lens case.

Each test builds its own clean seed under `tmp_path` and registers a profile for it
for the test's duration, so the real corpus and the real seed registry stay untouched.
"""

from __future__ import annotations

import difflib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen import main
from eval_fixture_gen_lib.core import (
    SEEDS,
    MutationError,
    SeedProfile,
    generate,
    write_generated,
)
from eval_fixture_gen_lib.mutations_code import LT_TO_LE, lt_to_le_targets
from eval_fixture_gen_lib.mutations_code._sites import require_one_hunk

LENS = "correctness-review"
SEED = "cr-clean-slot-limits"
SEED_FILE = "slots.py"
# Two `<` comparison sites (`used < capacity`, the left half of `0 < port <= 65535`);
# the `<` in the comment, the docstring and the string literal are not sites.
SEED_SOURCE = '''\
"""Slot limits: a count is under a limit when count < limit."""


def has_room(used, capacity):
    # room means strictly fewer than capacity: used < capacity
    return used < capacity


def is_valid_port(port):
    return 0 < port <= 65535


def describe(count):
    return "fewer than 3: <" if count > 3 else "many"
'''
SEED_ENTRY = {
    "fixture": SEED,
    "applicableAgents": [LENS],
    "agents": {
        LENS: {
            "grader": "finding_ids",
            "requiredFields": ["issues"],
            "findingFields": ["issues"],
            "clean": True,
            "expectedFindingIds": [],
            "maxFindings": 0,
        }
    },
}


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temp corpus with one clean code seed, registered as a `correctness-review` seed."""
    return build_corpus(tmp_path, monkeypatch, SEED_SOURCE)


def build_corpus(
    root: Path, monkeypatch: pytest.MonkeyPatch, source: str, seed: str = SEED
) -> Path:
    fixtures, expected = root / "fixtures", root / "expected"
    (fixtures / seed).mkdir(parents=True)
    expected.mkdir()
    (fixtures / seed / SEED_FILE).write_text(source, encoding="utf-8", newline="\n")
    entry = {**SEED_ENTRY, "fixture": seed}
    (expected / f"{seed}.json").write_text(json.dumps(entry), encoding="utf-8")
    monkeypatch.setitem(
        SEEDS,
        seed,
        SeedProfile(
            stem=seed,
            agent=LENS,
            targets={LT_TO_LE: lt_to_le_targets(SEED_FILE, source)},
        ),
    )
    return root


def run_generator(corpus: Path, index: int) -> list[Path]:
    generated = generate(
        SEED, LT_TO_LE, index, corpus / "fixtures", corpus / "expected"
    )
    return write_generated(generated, corpus / "fixtures", corpus / "expected")


def test_a_code_mutation_writes_one_fixture_and_one_labelled_entry(corpus: Path):
    run_generator(corpus, 1)

    stem = f"{SEED}-{LT_TO_LE}-1"
    mutant = (corpus / "fixtures" / stem / SEED_FILE).read_text(encoding="utf-8")
    entry = json.loads((corpus / "expected" / f"{stem}.json").read_text("utf-8"))
    block = entry["agents"][LENS]
    (planted,) = block["expectedFindingIds"]
    assert "return used <= capacity" in mutant
    assert entry["applicableAgents"] == [LENS]
    assert planted["anyOf"]
    assert planted["severityAnyOf"]
    assert block["_calibration"]["generator"] == "scripts/eval_fixture_gen.py"
    assert block["_calibration"]["mutation"] == f"{LT_TO_LE}:1"
    assert block["_calibration"]["seed"] == SEED


def test_the_generator_cli_offers_the_code_mutation():
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "eval_fixture_gen.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert LT_TO_LE in result.stdout


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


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


@pytest.mark.parametrize(
    ("index", "seed_line", "mutant_line"),
    [
        (1, "    return used < capacity", "    return used <= capacity"),
        (2, "    return 0 < port <= 65535", "    return 0 <= port <= 65535"),
    ],
)
def test_a_mutant_differs_from_its_seed_in_one_hunk_at_the_chosen_site(
    corpus: Path, index: int, seed_line: str, mutant_line: str
):
    run_generator(corpus, index)

    mutant = (corpus / "fixtures" / f"{SEED}-{LT_TO_LE}-{index}" / SEED_FILE).read_text(
        encoding="utf-8"
    )
    matcher = difflib.SequenceMatcher(
        None, SEED_SOURCE.splitlines(), mutant.splitlines()
    )
    changes = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    assert len(changes) == 1
    tag, seed_start, seed_end, mutant_start, mutant_end = changes[0]
    assert tag == "replace"
    assert SEED_SOURCE.splitlines()[seed_start:seed_end] == [seed_line]
    assert mutant.splitlines()[mutant_start:mutant_end] == [mutant_line]


def test_a_mutant_that_differs_in_two_hunks_is_refused():
    seed = "a < b\nmiddle\nc < d\n"
    mutant = "a <= b\nmiddle\nc <= d\n"

    with pytest.raises(MutationError, match="2 hunks"):
        require_one_hunk(SEED_FILE, seed, mutant)


def run_cli(corpus: Path, index: int) -> int:
    return main(
        [
            "--seed", SEED,
            "--mutation", LT_TO_LE,
            "--index", str(index),
            "--fixtures-dir", str(corpus / "fixtures"),
            "--expected-dir", str(corpus / "expected"),
        ]
    )  # fmt: skip


NO_SITE_SOURCE = "def is_full(used, capacity):\n    return used >= capacity\n"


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

    code = run_cli(corpus, 3)

    stderr = capsys.readouterr().err
    assert code == 1
    for fragment in (SEED, LT_TO_LE, "the fixture has 2"):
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
