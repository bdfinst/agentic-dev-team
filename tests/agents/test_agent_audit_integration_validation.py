"""Integration validation: the agent-audit hooks import and compile cleanly.

Ported from tests/agents/agent_audit_integration_validation_tests.bats
(issue #675: bats -> pytest).
"""

from __future__ import annotations

import subprocess
import sys

from _repo_root import REPO_ROOT

HOOKS = REPO_ROOT / "plugins" / "dev-team" / "hooks"


def test_mutation_gate_hook_import_clean() -> None:
    hook = HOOKS / "mutation_gate.py"
    code = (
        "import importlib.util, pathlib; "
        f"p = pathlib.Path({str(hook)!r}); "
        "s = importlib.util.spec_from_file_location('mutation_gate', p); "
        "m = importlib.util.module_from_spec(s); "
        "s.loader.exec_module(m); print('ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok" in result.stdout


def test_eval_compliance_check_hook_import_clean() -> None:
    hook = HOOKS / "eval_compliance_check.py"
    code = (
        "import importlib.util, pathlib; "
        f"p = pathlib.Path({str(hook)!r}); "
        "s = importlib.util.spec_from_file_location('eval_compliance_check', p); "
        "m = importlib.util.module_from_spec(s); "
        "s.loader.exec_module(m); print('ok')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok" in result.stdout


def test_both_hooks_parse_cleanly_under_py_compile() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "py_compile",
            str(HOOKS / "mutation_gate.py"),
            str(HOOKS / "eval_compliance_check.py"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
