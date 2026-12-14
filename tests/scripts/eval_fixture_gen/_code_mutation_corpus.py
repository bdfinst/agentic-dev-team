"""A temp corpus with one clean code seed, shared by the code-mutation tests.

Each test registers a profile for its seed for the test's duration, so the real
corpus and the real seed registry stay untouched.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen import main
from eval_fixture_gen_lib.core import SEEDS, SeedProfile, generate, write_generated
from eval_fixture_gen_lib.mutations_code.comparison import LT_TO_LE, lt_to_le_targets

LENS = "correctness-review"
SEED = "test-code-seed"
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
NO_SITE_SOURCE = "def is_full(used, capacity):\n    return used >= capacity\n"


def build_corpus(root: Path, monkeypatch: pytest.MonkeyPatch, source: str) -> Path:
    """Write `source` as the seed under `root` and register its `lt-to-le` profile."""
    fixtures, expected = root / "fixtures", root / "expected"
    (fixtures / SEED).mkdir(parents=True)
    expected.mkdir()
    (fixtures / SEED / SEED_FILE).write_text(source, encoding="utf-8", newline="\n")
    (expected / f"{SEED}.json").write_text(json.dumps(SEED_ENTRY), encoding="utf-8")
    monkeypatch.setitem(
        SEEDS,
        SEED,
        SeedProfile(
            stem=SEED,
            agent=LENS,
            targets={LT_TO_LE: lt_to_le_targets(SEED_FILE, source)},
        ),
    )
    return root


def run_generator(corpus: Path, index: int) -> list[Path]:
    """Generate and write the case; the result is `[fixture dir, expected file]`."""
    generated = generate(
        SEED, LT_TO_LE, index, corpus / "fixtures", corpus / "expected"
    )
    return write_generated(generated, corpus / "fixtures", corpus / "expected")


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


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
