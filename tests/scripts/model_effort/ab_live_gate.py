"""Shared corpus builder and gate runner for the live-gate tests (`scripts/eval_live_gate.py`).

A stub executable stands in for `claude`. The gate is run as a subprocess, as CI runs
it, and its `actuals.json` is graded by the real `scripts/eval_grade.py`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from ab_inputs import write_agent_file
from ab_stub_claude import (
    StubClaude,
    init_event,
    result_event,
    stream_of,
    tool_use_event,
)

from _repo_root import REPO_ROOT

GATE = REPO_ROOT / "scripts" / "eval_live_gate.py"
GRADER = REPO_ROOT / "scripts" / "eval_grade.py"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"

MODEL_ID = "claude-opus-5-5"
# A call that must finish: long enough for a stub to start on a loaded machine.
GENEROUS_TIMEOUT_SECONDS = 30
# A call that must expire: the stub sleeps well past it.
EXPIRING_TIMEOUT_SECONDS = 6
STUB_RUN_SECONDS = 60
TASK = "Review `{fixture}` and answer with the JSON object only."
PASS_OUTPUT = {"status": "pass", "issues": [], "summary": "Nothing to report."}
SPEC_REVIEWER_OUTPUT = {
    "criterionResults": [{"id": "c1", "met": True, "evidence": ["a", {"b": None}]}],
    "extra": 1.5,
}
PLAN_CRITIC_OUTPUT = {"verdict": "approve", "reasons": [], "score": 0.5}


def stream(text: str, *tool_names: str) -> str:
    events = [tool_use_event(*tool_names)] if tool_names else []
    return stream_of(
        init_event(MODEL_ID), *events, result_event(text, model_usage={MODEL_ID: {}})
    )


def answer(output: dict) -> dict:
    """A stub call that prints `output` as the agent's JSON object."""
    return {"stdout": stream(json.dumps(output))}


@dataclass
class Corpus:
    """A throwaway eval corpus: agent files, expected entries, fixtures and a plugin root."""

    root: Path
    agents: Path = field(init=False)
    expected: Path = field(init=False)
    fixtures: Path = field(init=False)
    plugin: Path = field(init=False)

    def __post_init__(self) -> None:
        self.agents, self.expected, self.fixtures, self.plugin = (
            self.root / name for name in ("agents", "answer-key", "fixtures", "plugin")
        )
        for directory in (
            self.agents,
            self.expected,
            self.fixtures,
            self.plugin / "knowledge",
        ):
            directory.mkdir(parents=True)

    def add_agent(self, name: str, tools: str = "Read, Grep") -> None:
        write_agent_file(
            self.agents,
            name,
            tools,
            model="opus",
            effort="high",
            body=f"You are {name}.",
        )

    def add_pair(
        self,
        stem: str,
        agent: str = "plan-critic",
        *,
        grader: str | None = None,
        content: str = "# Plan\n",
    ) -> Path:
        """Add an agent pair graded as `pass`, its fixture file and, once, the agent."""
        if not (self.agents / f"{agent}.md").exists():
            self.add_agent(agent)
        entry = {"expectedStatus": "pass", "task": TASK}
        if grader:
            entry["grader"] = grader
        self.write_expected(
            stem, {"applicableAgents": [agent], "agents": {agent: entry}}
        )
        fixture = self.fixtures / f"{stem}.md"
        fixture.write_text(content, encoding="utf-8")
        return fixture

    def write_expected(self, stem: str, entry: dict) -> None:
        (self.expected / f"{stem}.json").write_text(
            json.dumps({"fixture": f"{stem}.md", **entry}), encoding="utf-8"
        )

    def gate_argv(
        self, stub: StubClaude, *args: str, timeout: float = GENEROUS_TIMEOUT_SECONDS
    ) -> list[str]:
        return [
            sys.executable,
            str(GATE),
            "--expected-dir",
            str(self.expected),
            "--fixtures-dir",
            str(self.fixtures),
            "--agents-dir",
            str(self.agents),
            "--plugin-root",
            str(self.plugin),
            "--claude-bin",
            str(stub.path),
            "--timeout",
            str(timeout),
            *args,
        ]

    def gate(
        self, stub: StubClaude, *args: str, timeout: float = GENEROUS_TIMEOUT_SECONDS
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            self.gate_argv(stub, *args, timeout=timeout),
            capture_output=True,
            text=True,
            check=False,
        )

    def grade(self, actuals: Path) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                str(GRADER),
                "--expected-dir",
                str(self.expected),
                "--actuals",
                str(actuals),
            ],
            capture_output=True,
            text=True,
            check=False,
        )


def run(corpus: Corpus, stub: StubClaude, out: Path, *args: str, **kwargs):
    result = corpus.gate(stub, "--out", str(out), *args, **kwargs)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(out.read_text(encoding="utf-8"))


class GateFixtures:
    """Fixtures for a test class that runs the gate: a corpus, a stub `claude` and an actuals path.

    They are methods of a base class, not module fixtures, so a test file need not
    import a fixture by name and shadow it with a parameter.
    """

    @pytest.fixture
    def corpus(self, tmp_path: Path) -> Corpus:
        return Corpus(tmp_path / "corpus")

    @pytest.fixture
    def stub(self, tmp_path: Path) -> StubClaude:
        """A stub that answers every call with a passing verdict."""
        directory = tmp_path / "stub"
        directory.mkdir()
        return StubClaude(directory, **answer(PASS_OUTPUT))

    @pytest.fixture
    def out(self, tmp_path: Path) -> Path:
        return tmp_path / "actuals.json"
