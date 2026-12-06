"""Tests for scripts/eval_live_gate.py: each agent pair runs alone in its own process.

A stub executable stands in for `claude` and records its argv, cwd and the files it
saw. The gate is run as a subprocess, as CI runs it, and its `actuals.json` is graded
by the real `scripts/eval_grade.py`.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from ab_live_gate import (
    EXPIRING_TIMEOUT,
    GATE,
    PASS_OUTPUT,
    PLAN_CRITIC_OUTPUT,
    SPEC_REVIEWER_OUTPUT,
    STUB_RUN_SECONDS,
    Corpus,
    answer,
    run,
    stream,
)
from ab_stub_claude import StubClaude, flag_value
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


class TestIsolation:
    def test_each_pair_runs_alone_with_only_its_staged_fixture(self, corpus, stub, out):
        first = corpus.add_pair("alpha-clean", content="# Alpha\n")
        second = corpus.add_pair("beta-weak", content="# Beta\n")

        run(corpus, stub, out)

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

        run(corpus, stub, out)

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
        stub.queue(answer(SPEC_REVIEWER_OUTPUT), answer(PLAN_CRITIC_OUTPUT))

        actuals = run(corpus, stub, out)

        assert actuals == {
            "a-spec": {"agents": {"spec-reviewer": SPEC_REVIEWER_OUTPUT}},
            "b-plan": {"agents": {"plan-critic": PLAN_CRITIC_OUTPUT}},
        }

    def test_json_missing_contract_fields_passes_through_and_the_grader_fails_the_pair(
        self, corpus, stub, out
    ):
        corpus.add_pair("no-status")
        without_status = {"summary": "no status here", "extra": [1, 2]}
        stub.queue(answer(without_status))

        actuals = run(corpus, stub, out)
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
            {"stdout": stream("I could not decide.")},
            {"stdout": stream(json.dumps(PASS_OUTPUT), "Bash")},
            answer(PASS_OUTPUT),
        )

        actuals = run(corpus, stub, out, timeout=EXPIRING_TIMEOUT)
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

        run(corpus, failing, out)
        graded = corpus.grade(out)

        assert graded.returncode == 3, graded.stdout
        assert "harness_errors=3" in graded.stdout
        for stem in ("one", "two", "three"):
            assert f"! {stem}::plan-critic: dispatch_error" in graded.stdout

    def test_an_agent_that_cannot_be_set_up_is_a_dispatch_error_and_the_rest_stillrun(
        self, corpus, stub, out
    ):
        corpus.add_agent("writer", tools="Read, Edit")
        corpus.add_pair("a-write", "writer")
        corpus.add_pair("b-ghost", "ghost")
        (corpus.agents / "ghost.md").unlink()
        corpus.add_pair("c-fine")

        actuals = run(corpus, stub, out)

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

        actuals = run(corpus, stub, out)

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

        actuals = run(corpus, stub, out)

        assert sorted(actuals) == ["a-verdict", "b-findings"]
        assert len(stub.calls) == 2

    def test_only_limits_dispatch_to_the_named_agents(self, corpus, stub, out):
        corpus.add_pair("a-first", "plan-critic")
        corpus.add_pair("b-second", "spec-reviewer")

        actuals = run(corpus, stub, out, "--only", "spec-reviewer")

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

        actuals = run(corpus, stub, out, "--plan", str(plan))

        assert actuals == {"b-miss": {"agents": {"plan-critic": PASS_OUTPUT}}}
        assert len(stub.calls) == 1

    @pytest.mark.parametrize(
        "plan_text",
        [
            "not json",
            "[]",
            '{"hits": []}',
            '{"misses": "a::b"}',
            '{"misses": [1, 2]}',
            '{"misses": ["a::plan-critic", ["nested"]]}',
        ],
    )
    @pytest.mark.parametrize("mode", ["dispatch", "manifest"])
    def test_a_plan_that_is_not_a_list_of_pair_keys_is_a_usage_error(
        self, corpus, stub, out, tmp_path, plan_text, mode
    ):
        corpus.add_pair("a")
        plan = tmp_path / "plan.json"
        plan.write_text(plan_text)
        target = (
            ("--out", str(out))
            if mode == "dispatch"
            else ("--emit-skills-manifest", str(tmp_path / "manifest.json"))
        )

        result = corpus.gate(stub, *target, "--plan", str(plan))

        assert result.returncode == 2, result.stdout + result.stderr
        assert "cannot read plan" in result.stderr
        assert "Traceback" not in result.stderr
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

    def test_pairs_at_the_limitrun(self, corpus, stub, out):
        corpus.add_pair("a")
        corpus.add_pair("b")

        actuals = run(corpus, stub, out, "--max-pairs", "2")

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


def test_out_is_required_unless_a_manifest_is_requested(corpus, stub):
    corpus.add_pair("a")

    result = corpus.gate(stub)

    assert result.returncode == 2
    assert "--out is required" in result.stderr
    assert stub.calls == []
