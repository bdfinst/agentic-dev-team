"""Tests for scripts/eval_live_gate.py: each agent pair runs alone in its own process.

A stub executable stands in for `claude` and records its argv, cwd and the files it
saw. The gate is run as a subprocess, as CI runs it, and its `actuals.json` is graded
by the real `scripts/eval_grade.py`.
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
    flag_value,
    init_event,
    result_event,
    stream_of,
    tool_use_event,
)
from model_effort.fixtures import staged_name

from _repo_root import REPO_ROOT

GATE = REPO_ROOT / "scripts" / "eval_live_gate.py"
GRADER = REPO_ROOT / "scripts" / "eval_grade.py"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"

MODEL_ID = "claude-opus-5-5"
# A call that must finish: long enough for a stub to start on a loaded machine.
GENEROUS_TIMEOUT = 30
# A call that must expire: the stub sleeps well past it.
EXPIRING_TIMEOUT = 6
STUB_RUN_SECONDS = 60
TASK = "Review `{fixture}` and answer with the JSON object only."
PASS_OUTPUT = {"status": "pass", "issues": [], "summary": "Nothing to report."}
SPEC_REVIEWER_OUTPUT = {
    "criterionResults": [{"id": "c1", "met": True, "evidence": ["a", {"b": None}]}],
    "extra": 1.5,
}
PLAN_CRITIC_OUTPUT = {"verdict": "approve", "reasons": [], "score": 0.5}


def _stream(text: str, *tool_names: str) -> str:
    events = [tool_use_event(*tool_names)] if tool_names else []
    return stream_of(
        init_event(MODEL_ID), *events, result_event(text, model_usage={MODEL_ID: {}})
    )


def _answer(output: dict) -> dict:
    """A stub call that prints `output` as the agent's JSON object."""
    return {"stdout": _stream(json.dumps(output))}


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

    def gate(
        self, stub: StubClaude, *args: str, timeout: float = GENEROUS_TIMEOUT
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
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
            ],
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


@pytest.fixture
def corpus(tmp_path: Path) -> Corpus:
    return Corpus(tmp_path / "corpus")


@pytest.fixture
def stub(tmp_path: Path) -> StubClaude:
    directory = tmp_path / "stub"
    directory.mkdir()
    return StubClaude(directory, **_answer(PASS_OUTPUT))


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "actuals.json"


def _run(corpus: Corpus, stub: StubClaude, out: Path, *args: str, **kwargs):
    result = corpus.gate(stub, "--out", str(out), *args, **kwargs)
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(out.read_text(encoding="utf-8"))


class TestIsolation:
    def test_each_pair_runs_alone_with_only_its_staged_fixture(self, corpus, stub, out):
        first = corpus.add_pair("alpha-clean", content="# Alpha\n")
        second = corpus.add_pair("beta-weak", content="# Beta\n")

        _run(corpus, stub, out)

        calls = stub.calls
        assert len(calls) == 2
        assert len({call["cwd"] for call in calls}) == 2
        by_staged = {staged_name(f): f for f in (first, second)}
        for call in calls:
            (staged,) = call["files_before"]
            assert staged in by_staged
            assert call["files_before"][staged] == by_staged[staged].read_text()
            other = next(name for name in by_staged if name != staged)
            prompt = flag_value(call["argv"], "-p")
            assert staged in prompt
            assert other not in prompt

    def test_neither_cwd_nor_prompt_holds_the_answer_key_or_a_stem(
        self, corpus, stub, out
    ):
        corpus.add_pair("alpha-clean")
        corpus.add_pair("beta-weak")

        _run(corpus, stub, out)

        for call in stub.calls:
            cwd = Path(call["cwd"])
            assert cwd != corpus.expected
            assert corpus.expected not in cwd.parents
            assert call["symlinks"] == []
            argv = list(call["argv"])
            del argv[argv.index("--system-prompt") : argv.index("--system-prompt") + 2]
            seen = (" ".join(argv), call["stdin"], " ".join(call["files_before"]))
            for leaked in (
                "alpha-clean",
                "beta-weak",
                str(corpus.expected),
                corpus.expected.name,
            ):
                for text in seen:
                    assert leaked not in text

    def test_the_gate_reports_the_pair_count_before_dispatching(
        self, corpus, stub, out
    ):
        corpus.add_pair("alpha-clean")
        corpus.add_pair("beta-weak")

        result = corpus.gate(stub, "--out", str(out))

        assert "pairs to dispatch: 2" in result.stdout


class TestNativeOutput:
    def test_each_entry_deep_equals_the_agents_json_with_no_keys_added_or_removed(
        self, corpus, stub, out
    ):
        corpus.add_pair("a-spec", "spec-reviewer")
        corpus.add_pair("b-plan", "plan-critic")
        stub.queue(_answer(SPEC_REVIEWER_OUTPUT), _answer(PLAN_CRITIC_OUTPUT))

        actuals = _run(corpus, stub, out)

        assert actuals == {
            "a-spec": {"agents": {"spec-reviewer": SPEC_REVIEWER_OUTPUT}},
            "b-plan": {"agents": {"plan-critic": PLAN_CRITIC_OUTPUT}},
        }

    def test_json_missing_contract_fields_passes_through_and_the_grader_fails_the_pair(
        self, corpus, stub, out
    ):
        corpus.add_pair("no-status")
        without_status = {"summary": "no status here", "extra": [1, 2]}
        stub.queue(_answer(without_status))

        actuals = _run(corpus, stub, out)
        graded = corpus.grade(out)

        assert actuals == {"no-status": {"agents": {"plan-critic": without_status}}}
        assert graded.returncode == 1, graded.stdout
        assert "no-status::plan-critic" in graded.stdout
        assert "harness_errors=" not in graded.stdout


class TestFailuresAreClassedAndIsolated:
    def test_a_four_failure_mix_is_recorded_by_class_beside_a_success(
        self, corpus, stub, out
    ):
        for stem in ("p1-hangs", "p2-exits", "p3-no-json", "p4-bad-tool", "p5-ok"):
            corpus.add_pair(stem)
        stub.queue(
            {"sleep": STUB_RUN_SECONDS},
            {"exit_code": 1, "stderr": "boom"},
            {"stdout": _stream("I could not decide.")},
            {"stdout": _stream(json.dumps(PASS_OUTPUT), "Bash")},
            _answer(PASS_OUTPUT),
        )

        actuals = _run(corpus, stub, out, timeout=EXPIRING_TIMEOUT)
        graded = corpus.grade(out)

        classes = {
            stem: entry["agents"]["plan-critic"].get("harness_error", {}).get("class")
            for stem, entry in actuals.items()
        }
        assert classes == {
            "p1-hangs": "timeout",
            "p2-exits": "dispatch_error",
            "p3-no-json": "parse_failure",
            "p4-bad-tool": "dispatch_error",
            "p5-ok": None,
        }
        assert actuals["p5-ok"]["agents"]["plan-critic"] == PASS_OUTPUT
        assert "harness_errors=4" in graded.stdout
        assert graded.returncode == 0, graded.stdout

    def test_when_every_dispatch_fails_the_grader_exits_3_with_every_pair_under_harness_errors(
        self, corpus, out
    ):
        for stem in ("one", "two", "three"):
            corpus.add_pair(stem)
        failing = StubClaude(out.parent, exit_code=1, stderr="boom")

        _run(corpus, failing, out)
        graded = corpus.grade(out)

        assert graded.returncode == 3, graded.stdout
        assert "harness_errors=3" in graded.stdout
        for stem in ("one", "two", "three"):
            assert f"! {stem}::plan-critic: dispatch_error" in graded.stdout

    def test_an_agent_that_cannot_be_set_up_is_a_dispatch_error_and_the_rest_still_run(
        self, corpus, stub, out
    ):
        corpus.add_agent("writer", tools="Read, Edit")
        corpus.add_pair("a-write", "writer")
        corpus.add_pair("b-ghost", "ghost")
        (corpus.agents / "ghost.md").unlink()
        corpus.add_pair("c-fine")

        actuals = _run(corpus, stub, out)

        assert (
            actuals["a-write"]["agents"]["writer"]["harness_error"]["class"]
            == "dispatch_error"
        )
        assert (
            actuals["b-ghost"]["agents"]["ghost"]["harness_error"]["class"]
            == "dispatch_error"
        )
        assert actuals["c-fine"]["agents"]["plan-critic"] == PASS_OUTPUT
        assert len(stub.calls) == 1

    def test_a_pair_with_no_fixture_is_a_dispatch_error(self, corpus, stub, out):
        corpus.add_pair("lost")
        (corpus.fixtures / "lost.md").unlink()
        corpus.add_pair("found")

        actuals = _run(corpus, stub, out)

        assert (
            actuals["lost"]["agents"]["plan-critic"]["harness_error"]["class"]
            == "dispatch_error"
        )
        assert actuals["found"]["agents"]["plan-critic"] == PASS_OUTPUT


class TestWhichPairsRun:
    def test_only_pairs_graded_by_verdict_or_finding_ids_are_dispatched(
        self, corpus, stub, out
    ):
        corpus.add_pair("a-verdict")
        corpus.add_pair("b-findings", grader="finding_ids")
        corpus.add_pair("c-rubric", grader="rubric")
        corpus.add_pair("d-tests", grader="tests_pass")
        corpus.write_expected(
            "e-skill",
            {"applicableSkills": ["tdd"], "skills": {"tdd": {"gates": ["A"]}}},
        )

        actuals = _run(corpus, stub, out)

        assert sorted(actuals) == ["a-verdict", "b-findings"]
        assert len(stub.calls) == 2

    def test_only_limits_dispatch_to_the_named_agents(self, corpus, stub, out):
        corpus.add_pair("a-first", "plan-critic")
        corpus.add_pair("b-second", "spec-reviewer")

        actuals = _run(corpus, stub, out, "--only", "spec-reviewer")

        assert actuals == {"b-second": {"agents": {"spec-reviewer": PASS_OUTPUT}}}

    def test_a_cache_hit_in_the_plan_is_not_dispatched(
        self, corpus, stub, out, tmp_path
    ):
        corpus.add_pair("a-hit")
        corpus.add_pair("b-miss")
        plan = tmp_path / "plan.json"
        plan.write_text(
            json.dumps(
                {
                    "hits": ["a-hit::plan-critic"],
                    "misses": ["b-miss::plan-critic"],
                    "fingerprints": {
                        "a-hit::plan-critic": "x",
                        "b-miss::plan-critic": "y",
                    },
                }
            )
        )

        actuals = _run(corpus, stub, out, "--plan", str(plan))

        assert actuals == {"b-miss": {"agents": {"plan-critic": PASS_OUTPUT}}}
        assert len(stub.calls) == 1

    def test_a_plan_that_is_not_readable_is_a_usage_error(
        self, corpus, stub, out, tmp_path
    ):
        corpus.add_pair("a")
        plan = tmp_path / "plan.json"
        plan.write_text("not json")

        result = corpus.gate(stub, "--out", str(out), "--plan", str(plan))

        assert result.returncode == 2
        assert stub.calls == []


class TestMaxPairs:
    def test_more_pairs_than_the_limit_exits_2_before_dispatching_anything(
        self, corpus, stub, out
    ):
        corpus.add_pair("a")
        corpus.add_pair("b")

        result = corpus.gate(stub, "--out", str(out), "--max-pairs", "1")

        assert result.returncode == 2, result.stdout + result.stderr
        assert "pairs to dispatch: 2" in result.stdout
        assert stub.calls == []
        assert not out.exists()

    def test_pairs_at_the_limit_run(self, corpus, stub, out):
        corpus.add_pair("a")
        corpus.add_pair("b")

        actuals = _run(corpus, stub, out, "--max-pairs", "2")

        assert sorted(actuals) == ["a", "b"]

    def test_the_real_corpus_exceeds_a_limit_of_one_and_nothing_is_dispatched(
        self, stub, tmp_path
    ):
        result = subprocess.run(
            [
                sys.executable,
                str(GATE),
                "--out",
                "/dev/null",
                "--max-pairs",
                "1",
                "--claude-bin",
                str(stub.path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 2, result.stdout + result.stderr
        assert "pairs to dispatch:" in result.stdout
        assert "--max-pairs 1" in result.stderr
        assert stub.calls == []


class TestParallelDispatch:
    def test_jobs_above_one_still_records_every_pair(self, corpus, stub, out):
        stems = ["a", "b", "c", "d"]
        for stem in stems:
            corpus.add_pair(stem)

        actuals = _run(corpus, stub, out, "--jobs", "2")

        assert sorted(actuals) == stems
        for stem in stems:
            assert actuals[stem]["agents"]["plan-critic"] == PASS_OUTPUT

    def test_each_task_runs_in_its_own_interpreter(self):
        import os

        sys.path.insert(0, str(GATE.parent))
        try:
            import eval_live_gate
        finally:
            sys.path.remove(str(GATE.parent))

        with eval_live_gate.pair_executor(1) as pool:
            pids = [pool.submit(os.getpid).result() for _ in range(3)]

        assert len(set(pids)) == 3
        assert os.getpid() not in pids


class TestSkillsManifest:
    def test_the_manifest_maps_each_stem_to_its_skill_names_with_no_expectation_keys(
        self, corpus, stub, tmp_path
    ):
        corpus.add_pair("agent-only")
        corpus.write_expected(
            "skills-two",
            {
                "applicableSkills": ["tdd", "plan"],
                "skills": {
                    "tdd": {"gates": ["A"], "layers": ["unit"]},
                    "plan": {"gates": ["B"]},
                },
            },
        )
        manifest = tmp_path / "manifest.json"

        result = corpus.gate(stub, "--emit-skills-manifest", str(manifest))

        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(manifest.read_text()) == {"skills-two": ["tdd", "plan"]}
        assert stub.calls == []

    def test_the_shipped_manifest_lists_the_skills_pairs_of_the_real_corpus(
        self, tmp_path
    ):
        manifest = tmp_path / "manifest.json"
        expected_stems = {}
        for path in sorted(REAL_EXPECTED.glob("*.json")):
            skills = list(json.loads(path.read_text()).get("skills", {}))
            if skills:
                expected_stems[path.stem] = skills

        result = subprocess.run(
            [sys.executable, str(GATE), "--emit-skills-manifest", str(manifest)],
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 0, result.stdout + result.stderr
        written = json.loads(manifest.read_text())
        assert written == expected_stems
        assert written, "the real corpus has skills pairs"
        assert all(
            isinstance(name, str) for names in written.values() for name in names
        )


def test_out_is_required_unless_a_manifest_is_requested(corpus, stub):
    corpus.add_pair("a")

    result = corpus.gate(stub)

    assert result.returncode == 2
    assert "--out is required" in result.stderr
    assert stub.calls == []
