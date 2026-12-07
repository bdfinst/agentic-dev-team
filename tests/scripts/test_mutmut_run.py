"""scripts/mutmut_run.py: the pure pieces of the repo's mutmut 3 wrapper."""

from __future__ import annotations

import configparser
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest
from _mutation_test_helpers import hermetic_git_env

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"))
_SPEC = importlib.util.spec_from_file_location(
    "mutmut_run", REPO_ROOT / "scripts" / "mutmut_run.py"
)
mutmut_run = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mutmut_run)


def test_import_prefix_is_the_dotted_import_root():
    assert (
        mutmut_run.import_prefix("plugins/dev-team/hooks/lib")
        == "plugins.dev-team.hooks.lib."
    )
    assert mutmut_run.import_prefix(".") == ""


def test_build_config_limits_mutmut_to_one_module():
    parser = configparser.ConfigParser()
    parser.read_string(
        mutmut_run.build_config("a/m.py", ["a/test_m.py"], ["a", "pytest.ini"])
    )
    section = parser["mutmut"]
    assert section["source_paths"].split() == ["a/m.py"]
    assert section["pytest_add_cli_args_test_selection"].split() == ["a/test_m.py"]
    assert section["also_copy"].split() == ["a", "pytest.ini"]


def test_copy_tree_skips_ignored_files(tmp_path: Path, monkeypatch):
    for key in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_PREFIX"):
        monkeypatch.delenv(key, raising=False)
    for key, value in hermetic_git_env().items():
        monkeypatch.setenv(key, value)
    repo, copy = tmp_path / "repo", tmp_path / "copy"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "m.py").write_text("x = 1\n")
    (repo / ".gitignore").write_text("secret\n")
    (repo / "secret").write_text("s\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)

    top_level = mutmut_run.copy_tree(repo, copy)

    assert top_level == [".gitignore", "pkg"]
    assert (copy / "pkg" / "m.py").is_file()
    assert not (copy / "secret").exists()


@pytest.mark.parametrize(
    ("version", "child_code", "results", "expected"),
    [
        ("3.9.0", 0, {}, 2),
        (mutmut_run.PINNED_VERSION, 0, {}, 1),
        (mutmut_run.PINNED_VERSION, 3, {}, 3),
        (
            mutmut_run.PINNED_VERSION,
            0,
            {"a.py": {"mutants": [{"id": "m", "status": "Killed"}]}},
            0,
        ),
    ],
)
def test_run_exit_code(monkeypatch, version, child_code, results, expected):
    import mutmut3

    monkeypatch.setattr(mutmut_run.importlib.metadata, "version", lambda _: version)
    monkeypatch.setattr(mutmut_run, "copy_tree", lambda *_: [])
    monkeypatch.setattr(
        mutmut_run.subprocess,
        "run",
        lambda args, **_: subprocess.CompletedProcess(args, child_code),
    )
    monkeypatch.setattr(mutmut3, "read_results", lambda _: {"files": results})

    assert mutmut_run.run("a.py", ["t.py"], ".", None) == expected
