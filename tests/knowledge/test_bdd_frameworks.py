"""Content contract for the per-language BDD wire-in reference (epic #443,
issue #436). One section per language with the minimal steps to install
and run a BDD runner.

Ported from tests/knowledge/bdd_frameworks_tests.bats (issue #675:
bats -> pytest).
"""

from __future__ import annotations

import importlib.util
import re

import pytest

from _repo_root import REPO_ROOT

REF = (
    REPO_ROOT
    / "plugins"
    / "dev-team"
    / "knowledge"
    / "test-stack-profiles"
    / "bdd-frameworks.md"
)


MARKERS_PATH = (
    REPO_ROOT / "plugins" / "dev-team" / "scripts" / "lib" / "_bdd_markers.py"
)


def _load_markers():
    spec = importlib.util.spec_from_file_location("_bdd_markers", MARKERS_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def text() -> str:
    return REF.read_text(encoding="utf-8")


def test_bdd_frameworks_md_exists() -> None:
    assert REF.is_file()


# contract-pin: command: install commands the doc tells agents to run per language
def test_each_language_documents_install_command(text: str) -> None:
    assert re.search(r"npm install .*@cucumber/cucumber", text)
    assert "cucumber-junit-platform-engine" in text
    assert "dotnet add package Reqnroll" in text
    assert re.search(r"go get .*godog", text)


def test_documents_every_pending_marker_the_stub_gate_scans_for(text: str) -> None:
    """The gate's marker table is read live, so a marker added or renamed
    there that the doc does not show fails here."""
    markers = {
        marker
        for _label, ext_markers in _load_markers().MARKERS_BY_EXT.values()
        for marker in ext_markers
    }
    missing = sorted(m for m in markers if m not in text)
    assert not missing, f"{REF.name} does not show pending markers: {missing}"
