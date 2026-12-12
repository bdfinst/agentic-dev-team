"""The test-smell-review finders, and the seeds and corpus they generate.

Each finder case gives a small test file and reads the changes it returns, so a
change that plants the wrong smell or points at the wrong line is seen here. The
corpus cases hold every real seed and generated case to the lens contract.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ on sys.path first)
import pytest
from _label_checks import changed_files, contract_problems, label_problems

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "scripts" / "lib") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import eval_fixture_coverage as coverage
from eval_fixture_gen_lib.core import SEEDS, generate
from eval_fixture_gen_lib.mutations_code import smell
from eval_fixture_gen_lib.mutations_code._edit import replace_site
from eval_fixture_gen_lib.mutations_code.tests_family import SeedSpec

REAL_FIXTURES = REPO_ROOT / "evals" / "fixtures"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"
SEED_TEST_TIMEOUT_SECONDS = 120


def mutate(finder, text: str, index: int = 0) -> str:
    change = finder("test_x.py", {"test_x.py": text})[index]
    assert change.blocked is None
    return replace_site(text, change, change.replacement)


def test_roulette_strips_the_messages_of_a_run_of_three_but_not_of_two():
    run = (
        "def test_a():\n"
        '    assert a == 1, "a"\n'
        '    assert b == 2, "b"\n'
        '    assert c == 3, "c"\n'
    )
    pair = run.replace('    assert c == 3, "c"\n', "")

    assert mutate(smell.find_assertion_roulette, run) == (
        "def test_a():\n    assert a == 1\n    assert b == 2\n    assert c == 3\n"
    )
    assert smell.find_assertion_roulette("test_x.py", {"test_x.py": pair}) == []


def test_roulette_ignores_a_run_that_already_has_a_bare_assertion():
    text = 'def test_a():\n    assert a == 1\n    assert b == 2, "b"\n    assert c == 3, "c"\n'

    assert smell.find_assertion_roulette("test_x.py", {"test_x.py": text}) == []


def test_eager_merge_joins_two_tests_into_the_first():
    text = (
        "def test_a():\n    x = 1\n    assert x == 1\n\n\n"
        "def test_b():\n    y = 2\n    assert y == 2\n"
    )

    merged = mutate(smell.find_eager_test, text)

    assert "def test_b" not in merged
    assert [fn.name for fn in ast.parse(merged).body] == ["test_a"]
    assert "y = 2" in merged and "assert y == 2" in merged


def test_eager_merge_is_blocked_for_a_test_that_takes_a_fixture():
    text = (
        "def test_a():\n    assert 1\n\n\ndef test_b(tmp_path):\n    assert tmp_path\n"
    )

    (change,) = smell.find_eager_test("test_x.py", {"test_x.py": text})

    assert "fixture" in change.blocked


def test_conditional_logic_guards_the_assertion_and_skips_a_call_or_none_check():
    text = (
        "def test_a():\n    result = f()\n    assert result == 1\n"
        "    assert g() == 2\n    assert result == None\n"
    )

    changes = smell.find_conditional_logic("test_x.py", {"test_x.py": text})

    assert len(changes) == 1
    assert mutate(smell.find_conditional_logic, text).splitlines()[2:4] == [
        "    if result is not None:",
        "        assert result == 1",
    ]


def test_unseeded_rng_drops_the_seed_and_names_the_tests_that_use_the_helper():
    text = (
        "import random\n\n\ndef sample():\n    return random.Random(7)\n\n\n"
        "def test_a():\n    assert sample()\n"
    )

    (change,) = smell.find_unseeded_rng("test_x.py", {"test_x.py": text})

    assert "random.Random()" in replace_site(text, change, change.replacement)
    assert "test_a" in change.anchors


def test_real_sleep_needs_the_time_module_and_skips_a_raises_test():
    body = "def test_a():\n    assert 1\n"

    assert smell.find_real_sleep("test_x.py", {"test_x.py": body}) == []
    slept = mutate(smell.find_real_sleep, "import time\n\n\n" + body)
    assert f"    time.sleep({smell.SLEEP_SECONDS})\n    assert 1" in slept
    raising = "import time\nimport pytest\n\n\ndef test_a():\n    with pytest.raises(E):\n        f()\n    assert 1\n"
    assert smell.find_real_sleep("test_x.py", {"test_x.py": raising}) == []


def test_stub_call_check_covers_both_stub_forms_and_blocks_a_test_that_checks_calls():
    text = (
        "def test_a():\n    s = Mock()\n    s.get.return_value = 1\n    assert f(s) == 1\n\n\n"
        "def test_b():\n    c = Mock(return_value=2)\n    assert f(c) == 2\n\n\n"
        "def test_c():\n    s = Mock()\n    s.get.return_value = 1\n    f(s)\n    s.get.assert_called_once()\n"
    )

    changes = smell.find_stub_call_check("test_x.py", {"test_x.py": text})

    assert [c.blocked is None for c in changes] == [True, True, False]
    assert mutate(smell.find_stub_call_check, text).count("s.get.assert_called()") == 1


def test_mystery_guest_replaces_only_a_long_text_literal():
    text = 'def test_a():\n    raw = "alpha,beta\\ngamma,delta"\n    n = "x"\n    assert f(raw) == 2\n'

    (change,) = smell.find_mystery_guest("test_x.py", {"test_x.py": text})

    assert ".read_text()" in replace_site(text, change, change.replacement)
    assert "test_a.txt" in change.replacement


# --- the real seeds and the corpus ------------------------------------------------


def seed_tree(spec: SeedSpec) -> dict[str, str]:
    return smell.load_tree(REAL_FIXTURES / spec.stem)


def free_targets(spec: SeedSpec):
    for kind, targets in SEEDS[spec.stem].targets.items():
        for index, target in enumerate(targets, start=1):
            if not target.blocked:
                yield kind, index, target


@pytest.mark.parametrize("spec", smell.SEED_SPECS, ids=lambda spec: spec.stem)
def test_every_usable_site_of_a_real_seed_changes_one_file_in_one_hunk_and_parses(
    spec: SeedSpec,
) -> None:
    seed = seed_tree(spec)
    problems = []
    for kind, index, target in free_targets(spec):
        if kind in ("rename", "add-docstring"):
            continue
        tree = generate(spec.stem, kind, index, REAL_FIXTURES, REAL_EXPECTED).tree
        ast.parse(tree[spec.path])
        assert changed_files(seed, tree) == [spec.path], f"{kind} {index}"
        problems += label_problems(seed, tree, target.finding_id)
        problems += contract_problems(target.provenance, spec.lens)

    assert problems == []


@pytest.mark.parametrize("spec", smell.SEED_SPECS, ids=lambda spec: spec.stem)
def test_a_real_seed_is_clean_for_its_lens_and_its_own_tests_pass(
    spec: SeedSpec, tmp_path: Path
) -> None:
    entry = json.loads((REAL_EXPECTED / f"{spec.stem}.json").read_text("utf-8"))
    shutil.copytree(REAL_FIXTURES / spec.stem, tmp_path / "seed")

    run = subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=tmp_path / "seed",
        capture_output=True,
        text=True,
        check=False,
        timeout=SEED_TEST_TIMEOUT_SECONDS,
    )

    assert entry["applicableAgents"] == [spec.lens]
    assert entry["agents"][spec.lens]["clean"] is True
    assert run.returncode == 0, run.stdout[-800:]


def lens_row(expected_dir: Path):
    rows = coverage.coverage(
        REPO_ROOT / "plugins" / "dev-team" / "agents",
        expected_dir,
        REAL_FIXTURES,
        coverage.LENS_VALIDATION_PROFILE,
    )
    return next(row for row in rows if row.agent == smell.TEST_SMELL)


def test_the_committed_corpus_meets_the_lens_validation_minimums():
    row = lens_row(REAL_EXPECTED)

    assert row.gap_lines(coverage.LENS_VALIDATION_PROFILE) == []


def test_the_gate_fails_when_the_generated_cases_are_missing(tmp_path: Path):
    kept = tmp_path / "expected"
    kept.mkdir()
    for path in REAL_EXPECTED.glob("lv-ts-*.json"):
        entry = json.loads(path.read_text("utf-8"))
        generated = entry["agents"][smell.TEST_SMELL]["_calibration"]["source"]
        if generated != "generated":
            shutil.copy(path, kept / path.name)

    row = lens_row(kept)

    assert row.gap_lines(coverage.LENS_VALIDATION_PROFILE)
