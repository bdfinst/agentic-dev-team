"""Layout of the PR gate's shared modules: each shared function has one
definition site, and the leaf module stays a leaf."""

from __future__ import annotations

import ast
from pathlib import Path

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_ROOT = _REPO_ROOT / "plugins" / "dev-team"
_BRANCH_DIFF = _PLUGIN_ROOT / "hooks" / "lib" / "branch_diff.py"
_BRANCH_DIFF_NAMES = {"BranchDiff", "read_branch_diff", "git_diff_runner"}


def _shipped_sources() -> list[Path]:
    return [
        path
        for path in _PLUGIN_ROOT.rglob("*.py")
        if not {"tests", "node_modules"} & set(path.relative_to(_PLUGIN_ROOT).parts)
    ]


def _defined_names(path: Path) -> set[str]:
    """Class and function names defined in `path`, leaving out the stand-ins a
    degraded-import fallback (an `except ImportError` body) defines so a hook
    can fail closed when its library will not import."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fallback_nodes = {
        id(node)
        for handler in ast.walk(tree)
        if isinstance(handler, ast.ExceptHandler)
        for node in ast.walk(handler)
    }
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        and id(node) not in fallback_nodes
    }


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_the_branch_diff_reader_is_defined_only_in_branch_diff() -> None:
    definers = {
        path.relative_to(_PLUGIN_ROOT).as_posix()
        for path in _shipped_sources()
        if _defined_names(path) & _BRANCH_DIFF_NAMES
    }

    assert definers == {_BRANCH_DIFF.relative_to(_PLUGIN_ROOT).as_posix()}


def test_branch_diff_defines_every_name_of_the_reader() -> None:
    assert _BRANCH_DIFF_NAMES <= _defined_names(_BRANCH_DIFF)


def test_branch_diff_does_not_import_review_roster_coverage() -> None:
    assert "review_roster_coverage" not in _imported_modules(_BRANCH_DIFF)


def test_lane_defines_no_diff_runner_of_its_own() -> None:
    lane = _PLUGIN_ROOT / "scripts" / "lane.py"

    assert "run_diff" not in _defined_names(lane)


def test_lane_calls_git_diff_runner_and_formats_git_failures_with_git_message() -> None:
    lane = _PLUGIN_ROOT / "scripts" / "lane.py"
    called = {
        node.func.attr
        for node in ast.walk(ast.parse(lane.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }

    assert {"git_diff_runner", "git_message"} <= called


_WRITER = (
    _PLUGIN_ROOT / "skills" / "code-review" / "scripts" / "write_pr_review_gate.py"
)


def _writer_tree() -> ast.Module:
    return ast.parse(_WRITER.read_text(encoding="utf-8"))


def test_the_gate_writer_imports_no_importlib() -> None:
    assert not {
        module
        for module in _imported_modules(_WRITER)
        if module == "importlib" or module.startswith("importlib.")
    }


def test_the_gate_writer_loads_no_module_by_file_path() -> None:
    callees = {
        getattr(node.func, "id", None) or getattr(node.func, "attr", None)
        for node in ast.walk(_writer_tree())
        if isinstance(node, ast.Call)
    }

    assert "spec_from_file_location" not in callees


def test_the_gate_writer_names_no_pr_hook_file() -> None:
    names = {
        node.value
        for node in ast.walk(_writer_tree())
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    assert not {
        value
        for value in names
        if value == "pre_pr_review" or value.endswith("pre_pr_review.py")
    }


_EVIDENCE = _PLUGIN_ROOT / "hooks" / "lib" / "pr_review_evidence.py"
_EVIDENCE_NAMES = {
    "GateInputs",
    "GateVerdict",
    "PreparedGate",
    "evidence_verdict",
    "prepare_gate",
    "read_gate_inputs",
}


def test_the_evidence_check_is_defined_only_in_pr_review_evidence() -> None:
    definers = {
        path.relative_to(_PLUGIN_ROOT).as_posix()
        for path in _shipped_sources()
        if _defined_names(path) & _EVIDENCE_NAMES
    }

    assert definers == {_EVIDENCE.relative_to(_PLUGIN_ROOT).as_posix()}
    assert _EVIDENCE_NAMES <= _defined_names(_EVIDENCE)


def test_the_evidence_check_loads_neither_of_its_callers() -> None:
    assert not _imported_modules(_EVIDENCE) & {
        "pre_pr_review",
        "write_pr_review_gate",
    }
