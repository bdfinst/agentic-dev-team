"""Pytest tests for mutation_kill_loop_python.py's mutmut invocation
mechanics — the scoped ``mutmut run``, its ``mutants/`` lock, and survivor
extraction. Every mutmut subprocess is faked.

``run_for_file`` orchestration is in
``test_mutation_kill_loop_python_orchestration.py``, verify wiring in
``test_mutation_kill_loop_python_verify.py``, and CLI dispatch in
``test_mutation_kill_loop_python_cli.py``.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import mutation_kill_loop_python as loop
import pytest
from _mutation_kill_loop_python_test_helpers import _killed, _report, _survived
from _mutation_test_helpers import FORBIDDEN_LITERALS, SCRIPTS_DIR


@pytest.fixture
def mutmut(monkeypatch):
    """Pretend a supported mutmut is installed."""
    monkeypatch.setattr(loop.mutmut3, "version_problem", lambda: None)
    monkeypatch.setattr(loop.mutmut3, "argv", lambda: ["mutmut"])


def _fake_run(monkeypatch, *, returncode=0, raises=None, meta=None, output="boom\n"):
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        assert (kwargs["cwd"] / ".mutmut.lock").is_dir()
        if raises is not None:
            raise raises
        if meta is not None:
            target = kwargs["cwd"] / "mutants" / "src"
            target.mkdir(parents=True)
            (target / "a.py.meta").write_text(json.dumps(meta))
        else:
            (kwargs["cwd"] / "mutants").mkdir()
        return subprocess.CompletedProcess(argv, returncode, output, "")

    monkeypatch.setattr(loop.subprocess, "run", run)
    return calls


def test_run_scoped_mutmut_returns_results_and_removes_mutants(
    tmp_path: Path, monkeypatch, mutmut
):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").touch()
    calls = _fake_run(
        monkeypatch,
        meta={
            "exit_code_by_key": {"a.x_f__mutmut_1": 0},
            "source_span_by_key": {"a.x_f__mutmut_1": [4, 0, 4, 1]},
        },
    )

    report = loop.run_scoped_mutmut("src/a.py", cwd=tmp_path)

    assert calls[0][0] == ["mutmut", "run", "a.*"]
    assert calls[0][1]["timeout"] == loop._MUTMUT_RUN_TIMEOUT_S
    assert loop.extract_survivors(report, "src/a.py")[0]["location"] == {
        "start": {"line": 4}
    }
    assert not (tmp_path / "mutants").exists()
    assert not (tmp_path / ".mutmut.lock").exists()


@pytest.mark.parametrize(
    ("fake", "message"),
    [
        ({"returncode": 1}, "exited 1 for src/a.py:\nboom"),
        ({"raises": FileNotFoundError("no mutmut")}, "failed to start"),
        (
            {"raises": subprocess.TimeoutExpired("mutmut", 1)},
            "DEV_TEAM_MUTATION_MUTMUT_TIMEOUT_S",
        ),
    ],
)
def test_run_scoped_mutmut_failure_raises_and_releases_the_lock(
    tmp_path: Path, monkeypatch, mutmut, fake, message
):
    _fake_run(monkeypatch, **fake)

    with pytest.raises(RuntimeError, match=message):
        loop.run_scoped_mutmut("src/a.py", cwd=tmp_path)

    assert not (tmp_path / ".mutmut.lock").exists()
    assert not (tmp_path / "mutants").exists()


def test_run_scoped_mutmut_gives_an_empty_report_when_nothing_matches(
    tmp_path: Path, monkeypatch, mutmut
):
    _fake_run(monkeypatch, returncode=1, output="Filtered, but nothing matches\n")

    assert loop.run_scoped_mutmut("src/a.py", cwd=tmp_path) == {"files": {}}


def test_run_scoped_mutmut_reports_only_the_target_file(
    tmp_path: Path, monkeypatch, mutmut
):
    for name in ("a.py", "b.py"):
        (tmp_path / name).touch()
    monkeypatch.setattr(
        loop.mutmut3,
        "read_results",
        lambda _root: _report(_killed("1", "a.py", 1), _survived("2", "b.py", 2)),
    )
    _fake_run(monkeypatch)

    report = loop.run_scoped_mutmut(str(tmp_path / "a.py"), cwd=tmp_path)

    assert list(report["files"]) == ["a.py"]


def test_extract_survivors_includes_mutants_no_test_reaches():
    report = _report(("a.py", {"id": "1", "status": "NoCoverage"}))

    assert [m["id"] for m in loop.extract_survivors(report, "a.py")] == ["1"]


def test_run_scoped_mutmut_refuses_an_unsupported_version(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(loop.mutmut3, "version_problem", lambda: "too old")
    calls = _fake_run(monkeypatch)

    with pytest.raises(RuntimeError, match="too old"):
        loop.run_scoped_mutmut("src/a.py", cwd=tmp_path)

    assert calls == []


def test_acquire_mutmut_lock_times_out_when_already_held(tmp_path: Path):
    held = loop._acquire_mutmut_lock(tmp_path)
    try:
        with pytest.raises(RuntimeError, match="timed out"):
            loop._acquire_mutmut_lock(tmp_path, timeout=0.3)
    finally:
        loop._release_mutmut_lock(held)


def test_acquire_mutmut_lock_succeeds_once_released(tmp_path: Path):
    loop._release_mutmut_lock(loop._acquire_mutmut_lock(tmp_path))
    loop._release_mutmut_lock(loop._acquire_mutmut_lock(tmp_path, timeout=1))


# =============================================================================
# extract_survivors — delegates to mutation_report
# =============================================================================
def test_extract_survivors_filters_to_target_file():
    report = _report(
        _survived("Mutant #1", "src/a.py", 5),
        _survived("Mutant #2", "src/b.py", 9),
        _killed("Mutant #3", "src/a.py", 1),
    )
    survivors = loop.extract_survivors(report, "src/a.py")

    assert len(survivors) == 1
    assert survivors[0]["location"]["start"]["line"] == 5
    assert survivors[0]["mutatorName"] == "mutmut"


# =============================================================================
# Scenario: _release_mutmut_lock swallows a release-time OSError rather
# than masking whatever exception the run itself was raising (#1584 review).
# =============================================================================
def test_release_mutmut_lock_swallows_a_missing_directory(tmp_path: Path):
    lock_dir = tmp_path / ".mutmut.lock"
    lock_dir.mkdir()
    lock_dir.rmdir()  # already gone — simulates a race/double-release

    loop._release_mutmut_lock(lock_dir)  # must not raise


# =============================================================================
# Scenario: the mutmut lock timeout is overridable via env var, not a
# bare magic number (#1584 review, item 9) — mirrors mutation_kill_loop.py's
# _timeout_from_env pattern.
# =============================================================================
def test_mutmut_lock_timeout_is_overridable_via_env(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("DEV_TEAM_MUTATION_MUTMUT_LOCK_TIMEOUT_S", "77")
    import importlib

    reloaded = importlib.reload(loop)
    try:
        assert reloaded._MUTMUT_LOCK_TIMEOUT_S == 77
    finally:
        monkeypatch.delenv("DEV_TEAM_MUTATION_MUTMUT_LOCK_TIMEOUT_S", raising=False)
        importlib.reload(loop)


# =============================================================================
# No repo-specific literal leaked into the module — the cross-module sweep
# (checking every file in this split) lives in
# test_mutation_kill_loop_python_cli.py.
# =============================================================================
def test_module_source_carries_no_repo_specific_literal():
    source = (SCRIPTS_DIR / "mutation_kill_loop_python.py").read_text(encoding="utf-8")
    present = [literal for literal in FORBIDDEN_LITERALS if literal in source]
    assert present == [], f"repo-specific literals leaked into module: {present}"
