"""Tests for the mutmut adapter and the shared mutmut 3 contract.

Results are asserted against ``fixtures/mutmut3/src/calc/core.py.meta``,
recorded from a real mutmut 3.10.0 run: 1 killed, 4 survived, 2 with no
covering test.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_ROOT = _REPO_ROOT / "plugins" / "dev-team"
sys.path.insert(0, str(_PLUGIN_ROOT / "hooks"))

import mutmut3
from mutation_adapters import mutmut as mm

_FIXTURE = Path(__file__).parent / "fixtures" / "mutmut3"


def _write_recorded_results(root: Path = Path(".")) -> None:
    shutil.copytree(_FIXTURE, root / "mutants")
    source = root / "src" / "calc" / "core.py"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.touch()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ADAPTER_TIMEOUT", raising=False)
    monkeypatch.setattr(mm, "_changed_python_source", lambda: "src/calc/core.py")
    monkeypatch.setattr(mutmut3, "argv", lambda: ["mutmut"])
    return tmp_path


def _stub_mutmut(monkeypatch, returncode: int = 0, stdout: str = "", write=True):
    calls = []

    def fake_run(_seconds, argv, **_kwargs):
        calls.append(argv)
        if write:
            _write_recorded_results()
        return subprocess.CompletedProcess(argv, returncode, stdout=stdout)

    monkeypatch.setattr(mm.lib, "run_with_timeout", fake_run)
    return calls


def _stub_version(monkeypatch, outputs: dict[str, str]) -> None:
    def fake_run(argv, **_kwargs):
        probe = argv[-1]
        if probe not in outputs:
            return subprocess.CompletedProcess(argv, 2, stdout="")
        return subprocess.CompletedProcess(argv, 0, stdout=outputs[probe])

    monkeypatch.setattr(mutmut3.subprocess, "run", fake_run)


# --- version detection ------------------------------------------------------


@pytest.mark.parametrize("version", ["3.9.0", "3.10.0", "4.0.0"])
def test_detect_accepts_the_minimum_version_and_later(monkeypatch, version) -> None:
    _stub_version(monkeypatch, {"--version": f"mutmut, version {version}\n"})
    assert mm.mutmut_detect() is True


def test_detect_treats_an_unlaunchable_mutmut_as_absent(monkeypatch, capsys) -> None:
    def fail(*_args, **_kwargs):
        raise FileNotFoundError("mutmut")

    monkeypatch.setattr(mutmut3.subprocess, "run", fail)
    assert mm.mutmut_detect() is False
    assert "not installed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("outputs", "found"),
    [
        ({"version": "mutmut version 2.5.1\n"}, "mutmut 2.5 is not supported"),
        ({"--version": "mutmut, version 3.8.1\n"}, "mutmut 3.8 is not supported"),
        ({}, "mutmut not installed"),
    ],
)
def test_detect_rejects_and_names_the_required_version(
    monkeypatch, capsys, outputs, found
) -> None:
    _stub_version(monkeypatch, outputs)
    assert mm.mutmut_detect() is False
    out = capsys.readouterr().out
    assert found in out
    assert "mutmut>=3.9" in out


# --- run --------------------------------------------------------------------


def test_run_reports_survivors_from_recorded_results(project, monkeypatch) -> None:
    calls = _stub_mutmut(monkeypatch)
    out_file = project / "z.json"

    assert mm.mutmut_run(out_file) == 0

    assert calls == [["mutmut", "run", "calc.core.*"]]
    zero_kills = json.loads(out_file.read_text())
    assert [(z["file"], z["line"]) for z in zero_kills] == [
        ("src/calc/core.py", 6),
        ("src/calc/core.py", 6),
        ("src/calc/core.py", 11),
        ("src/calc/core.py", 11),
        ("src/calc/core.py", 15),
        ("src/calc/core.py", 15),
    ]
    assert zero_kills[0]["name"] == "mutant_calc.core.x_is_adult__mutmut_1"
    assert not (project / "mutants").exists()


def test_run_discards_results_left_by_an_earlier_run(project, monkeypatch) -> None:
    _write_recorded_results()
    _stub_mutmut(monkeypatch, write=False)
    out_file = project / "z.json"

    mm.mutmut_run(out_file)

    assert out_file.read_text() == "[]"


def test_run_restores_a_mutants_directory_that_was_already_there(
    project, monkeypatch
) -> None:
    (project / "mutants").mkdir()
    (project / "mutants" / "mine.txt").write_text("keep")
    _stub_mutmut(monkeypatch, write=False)

    mm.mutmut_run(project / "z.json")

    assert (project / "mutants" / "mine.txt").read_text() == "keep"
    assert not list(project.glob(".mutants-saved-*"))


def test_run_removes_partial_output_that_has_no_result_files(
    project, monkeypatch
) -> None:
    def die_after_copying(_seconds, argv, **_kwargs):
        Path("mutants", "tests").mkdir(parents=True)
        return subprocess.CompletedProcess(argv, 124, stdout="")

    monkeypatch.setattr(mm.lib, "run_with_timeout", die_after_copying)

    mm.mutmut_run(project / "z.json")

    assert not (project / "mutants").exists()


def _write_second_source_results() -> None:
    Path("other.py").touch()
    Path("mutants", "other.py.meta").write_text(
        '{"exit_code_by_key": {"other.x_f__mutmut_1": 0}}'
    )


@pytest.mark.parametrize(
    ("changed", "argv", "other_reported"),
    [
        ("src/calc/core.py", ["mutmut", "run", "calc.core.*"], False),
        ("", ["mutmut", "run"], True),
    ],
)
def test_run_scopes_the_report_to_the_changed_file(
    project, monkeypatch, changed, argv, other_reported
) -> None:
    monkeypatch.setattr(mm, "_changed_python_source", lambda: changed)
    calls = []

    def fake_run(_seconds, args, **_kwargs):
        calls.append(args)
        _write_recorded_results()
        _write_second_source_results()
        return subprocess.CompletedProcess(args, 0, stdout="")

    monkeypatch.setattr(mm.lib, "run_with_timeout", fake_run)
    out_file = project / "z.json"

    mm.mutmut_run(out_file)

    assert calls == [argv]
    files = {z["file"] for z in json.loads(out_file.read_text())}
    assert ("other.py" in files) is other_reported


@pytest.mark.parametrize(
    ("returncode", "message"),
    [
        (124, "timed out after 120s"),
        (1, "exited with code 1. Skipping mutation gate. Failed to run clean test"),
    ],
)
def test_run_skips_the_gate_when_mutmut_fails(
    project, monkeypatch, capsys, returncode, message
) -> None:
    _stub_mutmut(monkeypatch, returncode, stdout="Failed to run clean test\n")
    out_file = project / "z.json"

    assert mm.mutmut_run(out_file) == 0

    assert out_file.read_text() == "[]"
    assert message in capsys.readouterr().out
    assert not (project / "mutants").exists()


# --- shared contract --------------------------------------------------------


def test_read_results_maps_recorded_exit_codes_to_statuses(tmp_path) -> None:
    _write_recorded_results(tmp_path)
    mutants = mutmut3.read_results(tmp_path)["files"]["src/calc/core.py"]["mutants"]
    statuses = [m["status"] for m in mutants]
    assert (
        statuses.count("Killed"),
        statuses.count("Survived"),
        statuses.count("NoCoverage"),
    ) == (1, 4, 2)


def test_read_results_skips_result_files_without_a_project_source(tmp_path) -> None:
    shutil.copytree(_FIXTURE, tmp_path / "mutants" / "tests" / "fixtures")
    assert mutmut3.read_results(tmp_path) == {"files": {}}


def test_read_results_ignores_unreadable_and_unchecked_entries(tmp_path) -> None:
    mutants = tmp_path / "mutants"
    mutants.mkdir()
    (mutants / "bad.py.meta").write_text("not json")
    (tmp_path / "a.py").touch()
    (tmp_path / "bad.py").touch()
    (mutants / "a.py.meta").write_text(
        '{"exit_code_by_key": {"a.x_f__mutmut_1": null}}'
    )
    assert mutmut3.read_results(tmp_path) == {"files": {}}


# Expected values come from mutmut 3.10.0's own status table.
@pytest.mark.parametrize(
    ("code", "status"),
    [
        (0, "Survived"),
        (1, "Killed"),
        (3, "Killed"),
        (35, "Killed"),
        (37, "Killed"),
        (-11, "Killed"),
        (-9, "Killed"),
        (5, "NoCoverage"),
        (33, "NoCoverage"),
        (24, "Timeout"),
        (-24, "Timeout"),
        (36, "Timeout"),
        (152, "Timeout"),
        (255, "Timeout"),
    ],
)
def test_read_results_status_for_each_exit_code(tmp_path, code, status) -> None:
    (tmp_path / "a.py").touch()
    (tmp_path / "mutants").mkdir()
    (tmp_path / "mutants" / "a.py.meta").write_text(
        json.dumps({"exit_code_by_key": {"a.x_f__mutmut_1": code}})
    )
    [mutant] = mutmut3.read_results(tmp_path)["files"]["a.py"]["mutants"]
    assert (mutant["status"], mutant["location"]["start"]["line"]) == (status, None)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("src/calc/core.py", "calc.core.*"),
        ("pkg/mod.py", "pkg.mod.*"),
        ("src/calc/__init__.py", "calc.x*"),
    ],
)
def test_mutant_filter_matches_mutmut_module_naming(source, expected) -> None:
    assert mutmut3.mutant_filter(source) == expected


# ---------------------------------------------------------------------------
# _is_python_source() — pure predicate, previously wholly untested
# ---------------------------------------------------------------------------


def test_is_python_source_true_for_plain_py() -> None:
    assert mm._is_python_source("calculator.py") is True


def test_is_python_source_false_for_non_py_extension() -> None:
    assert mm._is_python_source("calculator.txt") is False


def test_is_python_source_false_for_test_prefixed_file() -> None:
    assert mm._is_python_source("test_calculator.py") is False


def test_is_python_source_false_for_underscore_test_suffix() -> None:
    assert mm._is_python_source("calculator_test.py") is False


def test_is_python_source_false_for_nested_test_path() -> None:
    assert mm._is_python_source("pkg/test_calculator.py") is False


# ---------------------------------------------------------------------------
# _derive_python_source() — prefix/suffix stripping + dir search order
# ---------------------------------------------------------------------------


def test_derive_python_source_strips_test_prefix_and_finds_src(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calculator.py").write_text("x = 1\n")
    assert mm._derive_python_source("test_calculator.py") == "src/calculator.py"


def test_derive_python_source_strips_test_suffix_and_finds_cwd(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "widget.py").write_text("x = 1\n")
    assert mm._derive_python_source("widget_test.py") == "widget.py"


def test_derive_python_source_checks_lib_directory(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "gadget.py").write_text("x = 1\n")
    assert mm._derive_python_source("test_gadget.py") == "lib/gadget.py"


def test_derive_python_source_falls_back_to_input_when_no_source(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert mm._derive_python_source("test_absent.py") == "test_absent.py"


# ---------------------------------------------------------------------------
# main() — argument handling + delegation to mutmut_run
# ---------------------------------------------------------------------------


def test_main_no_args_returns_2_with_exact_message(capsys) -> None:
    rc = mm.main([])
    assert rc == 2
    assert capsys.readouterr().err == "mutmut.py: OUTPUT_FILE argument required\n"


def test_main_delegates_first_arg_as_output_path(monkeypatch) -> None:
    captured = {}

    def fake_run(out_file):
        captured["out"] = out_file
        return 0

    monkeypatch.setattr(mm, "mutmut_run", fake_run)
    rc = mm.main(["result.json", "extra.json"])
    assert rc == 0
    assert captured["out"] == mm.Path("result.json")


def test_a_second_run_leaves_the_first_runs_results_alone(tmp_path):
    with mutmut3.fresh_results(tmp_path):
        (tmp_path / "mutants").mkdir()
        with pytest.raises(mutmut3.ResultsLocked), mutmut3.fresh_results(tmp_path):
            pass
        assert (tmp_path / "mutants").is_dir()

    assert not (tmp_path / ".mutmut.lock").exists()


def test_the_gate_skips_while_another_run_holds_the_lock(project, monkeypatch):
    calls = _stub_mutmut(monkeypatch)
    (project / ".mutmut.lock").mkdir()
    (project / "mutants").mkdir()

    assert mm.mutmut_run(project / "out.json") == 0

    assert calls == []
    assert (project / "mutants").is_dir()
    assert json.loads((project / "out.json").read_text()) == []


@pytest.mark.parametrize(
    ("code", "statuses"), [(4, ["Killed"]), (34, []), (None, [])], ids=str
)
def test_unlisted_exit_codes_count_and_non_results_do_not(tmp_path, code, statuses):
    (tmp_path / "m.py").touch()
    (tmp_path / "mutants").mkdir()
    (tmp_path / "mutants" / "m.py.meta").write_text(
        json.dumps({"exit_code_by_key": {"m.x_f__mutmut_1": code}})
    )

    files = mutmut3.read_results(tmp_path)["files"]

    assert [m["status"] for f in files.values() for m in f["mutants"]] == statuses
