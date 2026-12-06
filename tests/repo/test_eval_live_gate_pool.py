"""Tests for scripts/eval_live_gate.py's worker pool: one interpreter per pair, a dead worker, the manifest.

Same stub-claude setup as `test_eval_live_gate.py`; the shared builders live in `ab_live_gate`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from ab_live_gate import (
    GATE,
    PASS_OUTPUT,
    REAL_EXPECTED,
    Corpus,
    answer,
    run,
    stream,
)
from ab_stub_claude import StubClaude
from model_effort.fixtures import staged_name


@pytest.fixture
def corpus(tmp_path: Path) -> Corpus:
    return Corpus(tmp_path / "corpus")


@pytest.fixture
def stub(tmp_path: Path) -> StubClaude:
    directory = tmp_path / "stub"
    directory.mkdir()
    return StubClaude(directory, **answer(PASS_OUTPUT))


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "actuals.json"


class TestParallelDispatch:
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


# A stand-in `claude` that records which process spawned it (the pool worker) and,
# for the pair whose staged name its prompt holds, kills that worker.
WORKER_STUB = """#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
config = json.loads(%r)
argv = sys.argv[1:]
prompt = argv[argv.index("-p") + 1]
if not sys.stdin.isatty():
    sys.stdin.read()
with open(config["record"], "a") as record:
    record.write(str(os.getppid()) + "\\n")
target = config["die_for"]
if target and target in prompt:
    marker = Path(config["marker"])
    if config["always"] or not marker.exists():
        marker.touch()
        os.kill(os.getppid(), signal.SIGKILL)
        time.sleep(30)
sys.stdout.write(config["stdout"])
"""


@dataclass
class WorkerStub:
    path: Path
    record: Path
    marker: Path

    @property
    def parent_pids(self) -> list[int]:
        return [int(line) for line in self.record.read_text().split()]


def make_worker_stub(
    directory: Path, *, die_for: Path | None = None, always: bool = False
) -> WorkerStub:
    """A `claude` stub whose worker parent dies on the pair for `die_for`: once, or on every attempt."""
    config = {
        "record": str(directory / "parents.txt"),
        "marker": str(directory / "died"),
        "die_for": staged_name(die_for) if die_for else "",
        "always": always,
        "stdout": stream(json.dumps(PASS_OUTPUT)),
    }
    path = directory / "claude-worker-stub"
    path.write_text(WORKER_STUB % json.dumps(config), encoding="utf-8")
    path.chmod(0o755)
    (directory / "parents.txt").touch()
    return WorkerStub(path, directory / "parents.txt", directory / "died")


STUB_SLEEP_SECONDS = 20


@pytest.fixture
def worker_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "worker-stub"
    directory.mkdir()
    return directory


class TestEachPairHasItsOwnWorker:
    def test_the_gate_runs_every_pair_in_a_different_worker_process(
        self, corpus, worker_dir, out
    ):
        for stem in ("a", "b", "c"):
            corpus.add_pair(stem)
        worker = make_worker_stub(worker_dir)

        run(corpus, worker, out, "--jobs", "1")

        assert len(set(worker.parent_pids)) == 3

    def test_workers_are_not_reused_and_every_pair_is_recorded_when_jobs_exceed_one(
        self, corpus, worker_dir, out
    ):
        for stem in ("a", "b", "c", "d"):
            corpus.add_pair(stem)
        worker = make_worker_stub(worker_dir)

        actuals = run(corpus, worker, out, "--jobs", "2")

        assert len(set(worker.parent_pids)) == 4
        assert sorted(actuals) == ["a", "b", "c", "d"]
        for stem in actuals:
            assert actuals[stem]["agents"]["plan-critic"] == PASS_OUTPUT


class TestADeadWorker:
    def _corpus(self, corpus) -> Path:
        fixtures = [corpus.add_pair(stem) for stem in ("a", "b", "c", "d")]
        return fixtures[1]

    def test_a_pair_whose_worker_dies_once_is_retried_and_every_pair_holds_native_output(
        self, corpus, worker_dir, out
    ):
        victim = self._corpus(corpus)
        worker = make_worker_stub(worker_dir, die_for=victim)

        actuals = run(corpus, worker, out, "--jobs", "2")

        assert worker.marker.exists()
        assert {stem: e["agents"]["plan-critic"] for stem, e in actuals.items()} == {
            stem: PASS_OUTPUT for stem in ("a", "b", "c", "d")
        }

    def test_a_pair_whose_worker_dies_again_alone_is_a_dispatch_error_and_the_rest_keep_their_output(
        self, corpus, worker_dir, out
    ):
        victim = self._corpus(corpus)
        worker = make_worker_stub(worker_dir, die_for=victim, always=True)

        actuals = run(corpus, worker, out, "--jobs", "2")

        error = actuals["b"]["agents"]["plan-critic"]["harness_error"]
        assert error["class"] == "dispatch_error"
        assert "BrokenProcessPool" in error["detail"]
        for stem in ("a", "c", "d"):
            assert actuals[stem]["agents"]["plan-critic"] == PASS_OUTPUT


class TestPartialResults:
    def test_a_run_killed_mid_dispatch_leaves_the_pairs_it_finished_in_a_valid_out_file(
        self, corpus, stub, out
    ):
        corpus.add_pair("a-done")
        corpus.add_pair("b-hangs")
        stub.queue(answer(PASS_OUTPUT), {"sleep": STUB_SLEEP_SECONDS})
        gate = subprocess.Popen(
            corpus.gate_argv(stub, "--out", str(out), "--jobs", "1"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                done = out.exists() and json.loads(out.read_text() or "{}")
                if done:
                    break
                time.sleep(0.2)
            gate.kill()
        finally:
            gate.wait(timeout=30)

        assert json.loads(out.read_text()) == {
            "a-done": {"agents": {"plan-critic": PASS_OUTPUT}}
        }

    def test_no_temporary_file_is_left_beside_the_out_file(self, corpus, stub, out):
        corpus.add_pair("a")
        corpus.add_pair("b")

        run(corpus, stub, out)

        assert sorted(p.name for p in out.parent.iterdir() if p.is_file()) == [
            "actuals.json"
        ]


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

    def test_a_plan_limits_the_manifest_to_its_misses(self, corpus, stub, tmp_path):
        for stem in ("skills-hit", "skills-miss"):
            corpus.write_expected(
                stem,
                {
                    "applicableSkills": ["tdd", "plan"],
                    "skills": {"tdd": {"gates": ["A"]}, "plan": {"gates": ["B"]}},
                },
            )
        plan = tmp_path / "plan.json"
        plan.write_text(
            json.dumps(
                {
                    "hits": [
                        "skills-hit::tdd",
                        "skills-hit::plan",
                        "skills-miss::plan",
                    ],
                    "misses": ["skills-miss::tdd"],
                }
            )
        )
        manifest = tmp_path / "manifest.json"

        result = corpus.gate(
            stub, "--emit-skills-manifest", str(manifest), "--plan", str(plan)
        )

        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(manifest.read_text()) == {"skills-miss": ["tdd"]}
