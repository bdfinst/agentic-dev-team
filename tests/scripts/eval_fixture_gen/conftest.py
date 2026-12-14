"""Fixtures shared by the code-mutation tests."""

from pathlib import Path

import pytest
from _code_mutation_corpus import SEED_SOURCE, build_corpus


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temp corpus with one clean code seed, registered as a `correctness-review` seed."""
    return build_corpus(tmp_path, monkeypatch, SEED_SOURCE)
