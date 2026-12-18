"""Shared fixtures and fakes for tests/scripts/test_code_review_benchmark_*.py.

A plain importable module (leading underscore, not a conftest), the repo's
convention for helpers shared across test files. Each name here was defined in
one benchmark test file and copied into another; this module holds the single
definition. Putting the harness directory on `sys.path` is a side effect of
importing this module, so `cli` and `runner` resolve for every importer.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest

HARNESS_DIR = Path(__file__).resolve().parents[2] / "evals" / "code-review-benchmark"
if str(HARNESS_DIR) not in sys.path:
    sys.path.insert(0, str(HARNESS_DIR))

import cli


def make_case() -> dict[str, Any]:
    """A fresh benchmark case, so a test that edits it cannot leak into another."""
    return {
        "dataset": "defects4j",
        "project": "Lang",
        "bug_id": "1",
        "language": "java",
        "ground_truth_files": ["src/Foo.java"],
        "ground_truth_hunks": [
            {"file": "src/Foo.java", "start_line": 10, "end_line": 12}
        ],
        "description": None,
        "extra": {},
    }


def make_review_json() -> dict[str, Any]:
    """A fresh `/code-review --json` payload with one finding inside the case's hunk."""
    return {
        "overall": "warn",
        "agents": [
            {
                "agentName": "correctness-review",
                "status": "warn",
                "issues": [
                    {
                        "severity": "error",
                        "confidence": "high",
                        "file": "src/Foo.java",
                        "line": 11,
                        "message": "missing assignment",
                    }
                ],
                "summary": "1 issue",
            }
        ],
    }


def seed_checkout(workdir: str, files) -> None:
    for rel in files:
        path = Path(workdir) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("stub\n", encoding="utf-8")


def dispatch_result(
    review_json: dict[str, Any] | None = None, cost_usd: Any = 4.48
) -> dict[str, Any]:
    """A dispatch_fn return value shaped like the real `make_isolated_dispatch_fn`
    output: both the raw wrapper stdout AND the already-extracted `result_text`
    (the runner reads `result_text` directly; it does not re-parse `raw_stdout`),
    plus `cost_usd` (#1000) — defaults to a real measured value (#974) so tests
    exercise cost propagation by default rather than opting in."""
    result_text = json.dumps(make_review_json() if review_json is None else review_json)
    return {
        "raw_stdout": json.dumps({"result": result_text}),
        "result_text": result_text,
        "cost_usd": cost_usd,
    }


def write_jsonl(path: Path, records) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)


class FullFakeCase:
    """A dataset case whose `.bug_id` drives `_list_cases`' filtering and whose
    `.to_dict()` is what `cli.run()`'s dispatch path calls on every case."""

    def __init__(self, bug_id: str) -> None:
        self.bug_id = bug_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": "defects4j",
            "project": "Lang",
            "bug_id": self.bug_id,
            "language": "java",
            "ground_truth_files": [],
            "ground_truth_hunks": [],
            "description": None,
            "extra": {},
        }


def fake_list_bugs_full(project: str, home: str) -> list[FullFakeCase]:
    return [FullFakeCase(str(n)) for n in range(1, 6)]  # bug ids "1".."5"


def patch_run_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for everything `cli.run()` needs besides case selection —
    dataset bootstrap/detection and the actual dispatch loop — so tests can
    drive `cli.run()`/`cli.main()` end to end without real Defects4J/claude."""
    monkeypatch.setattr(
        cli.bootstrap,
        "ensure_defects4j_home",
        lambda explicit_home: {"home": "fake-home", "bin": "defects4j", "env": {}},
    )
    monkeypatch.setattr(cli.defects4j_adapter, "detect", lambda home, bin: True)
    monkeypatch.setattr(cli.defects4j_adapter, "list_bugs", fake_list_bugs_full)
    monkeypatch.setattr(cli.defects4j_adapter, "list_projects", lambda home: ["Lang"])
    monkeypatch.setattr(
        cli.report, "write_report", lambda results_dir: Path(results_dir) / "report.md"
    )


# Every fake cell home lives under this one directory, removed when the process exits.
_CELL_HOMES = tempfile.TemporaryDirectory(prefix="crb-retry-fake-homes-")


class RetryFakeIsolatedDispatch:
    """A `_load_isolated_dispatch()` fake whose `build_cmd` signature matches
    the real `isolated_dispatch.build_cmd`, including the `resume` kwarg."""

    SESSION_ID = "22222222-2222-2222-2222-222222222222"

    @staticmethod
    def make_cell_home():
        return Path(tempfile.mkdtemp(dir=_CELL_HOMES.name))

    @staticmethod
    def copy_auth_state(home):
        return True

    @classmethod
    def new_session_id(cls):
        return cls.SESSION_ID

    @staticmethod
    def build_env(home):
        return {}

    @staticmethod
    def build_cmd(prompt, session_id, model, cwd=None, resume=False):
        cmd = ["claude", "-p", prompt]
        cmd += ["--resume", session_id] if resume else ["--session-id", session_id]
        cmd += ["--output-format", "json", "--model", model]
        return cmd


def init_git_repo(path: Path) -> None:
    """An empty git repository at `path` (created if absent)."""
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def commit_file_at(repo: Path, name: str, content: str, when: float) -> None:
    """Commit `name` with `content`, authored and committed at epoch `when`.

    Signing is switched off so a developer's global `commit.gpgsign` cannot
    make a fixture commit fail or prompt."""
    stamp = f"{int(when)} +0000"
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": stamp,
        "GIT_COMMITTER_DATE": stamp,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", name], cwd=repo, check=True, env=env)
    subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", content.strip()],
        cwd=repo,
        check=True,
        env=env,
    )
