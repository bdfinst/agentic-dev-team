"""Single-pair dispatch: one agent against one fixture in its own staged cwd, native JSON out.

A stub executable stands in for `claude` and records its argv, cwd and the files it saw.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from ab_constants import TIMEOUT_SECONDS
from ab_inputs import (
    eval_paths_with,
    make_directory_fixture,
    make_file_fixture,
    write_agent_file,
    write_expected,
)
from ab_stub_claude import (
    StubClaude,
    flag_value,
    init_event,
    result_event,
    stream_of,
    tool_use_event,
)
from model_effort import dispatch, paths
from model_effort.agent_file import AgentFrontmatterError, UnknownAgentError
from model_effort.fixtures import staged_name
from model_effort.tools import WriteCapableAgentError

AGENT = "plan-critic"
AGENT_BODY = "You are the plan critic."
AGENT_TOOLS = "Read, Grep, Bash(graphify *)"
TASK = "Review `{fixture}` and answer with the JSON object only."
STEM = "all-criteria-met"
NATIVE = {
    "verdict": "approve",
    "criterionResults": [{"id": "c1", "met": True, "evidence": ["a", {"b": None}]}],
    "extra": 1.5,
}
ARM_MODEL_ID = "claude-opus-5-5"
STUB_RUN_SECONDS = 30
# A call expected to finish: long enough for a stub to start on a loaded machine.
CALL_TIMEOUT_SECONDS = TIMEOUT_SECONDS * 3
# A call expected to time out; the stub sleeps STUB_RUN_SECONDS, so any deadline works.
EXPIRING_TIMEOUT_SECONDS = 1


@pytest.fixture
def eval_paths(tmp_path: Path) -> paths.EvalPaths:
    agents, expected, fixtures, plugin = (
        tmp_path / name for name in ("agents", "answer-key", "fixtures", "plugin")
    )
    for directory in (agents, expected, fixtures, plugin / "knowledge"):
        directory.mkdir(parents=True)
    write_agent_file(
        agents, AGENT, AGENT_TOOLS, model="opus", effort="high", body=AGENT_BODY
    )
    write_expected(expected, STEM, AGENT, "pass")
    return eval_paths_with(
        agents_dir=agents,
        expected_dir=expected,
        fixtures_dir=fixtures,
        plugin_root=plugin,
    )


@pytest.fixture
def file_fixture(eval_paths: paths.EvalPaths) -> Path:
    return make_file_fixture(eval_paths.fixtures_dir, f"{STEM}.md", "# Plan\n")


def _stream(text: str, *tool_names: str) -> str:
    events = [tool_use_event(*tool_names)] if tool_names else []
    return stream_of(
        init_event(ARM_MODEL_ID),
        *events,
        result_event(text, model_usage={ARM_MODEL_ID: {}}),
    )


def _dispatch(
    stub: StubClaude,
    fixture: Path,
    eval_paths: paths.EvalPaths,
    *,
    agent: str = AGENT,
    task: str | None = TASK,
    timeout: float = CALL_TIMEOUT_SECONDS,
):
    return dispatch.dispatch_pair(
        fixture, agent, task, str(stub.path), timeout, eval_paths
    )


def _assert_isolated(call: dict, stem: str, eval_paths: paths.EvalPaths) -> None:
    """The call saw no answer key: nothing of it in the prompt, argv or stdin, and nothing linked or versioned in the cwd."""
    expected = eval_paths.expected_dir
    cwd = Path(call["cwd"])
    assert cwd != expected
    assert expected not in cwd.parents
    assert call["symlinks"] == []
    assert call["git_dirs"] == []
    seen = (" ".join(call["argv"]), call["stdin"])
    for leaked in (stem, str(expected), expected.name):
        for text in seen:
            assert leaked not in text


class TestNativeOutput:
    def test_native_json_is_returned_with_no_keys_added_or_removed(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        result = _dispatch(stub, file_fixture, eval_paths)

        assert result.native == NATIVE
        assert result.error_class is None

    def test_a_fenced_native_object_is_parsed_like_the_grader_parses_it(
        self, stub_dir, eval_paths, file_fixture
    ):
        fenced = f"Here you go:\n```json\n{json.dumps(NATIVE)}\n```\n"
        stub = StubClaude(stub_dir, stdout=_stream(fenced))

        result = _dispatch(stub, file_fixture, eval_paths)

        assert result.native == NATIVE


class TestIsolation:
    def test_cwd_holds_only_the_staged_fixture_and_the_prompt_names_only_it(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, file_fixture, eval_paths)

        (call,) = stub.calls
        staged = staged_name(file_fixture)
        assert call["files_before"] == {staged: "# Plan\n"}
        assert staged in flag_value(call["argv"], "-p")
        _assert_isolated(call, STEM, eval_paths)

    def test_a_directory_fixture_is_staged_whole_under_its_opaque_name(
        self, stub_dir, eval_paths
    ):
        fixture = make_directory_fixture(eval_paths.fixtures_dir)
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, fixture, eval_paths)

        (call,) = stub.calls
        staged = staged_name(fixture)
        assert sorted(call["files_before"]) == [
            f"{staged}/README.md",
            f"{staged}/src/app.py",
            f"{staged}/src/deep/util.py",
        ]
        assert staged in flag_value(call["argv"], "-p")
        _assert_isolated(call, fixture.name, eval_paths)

    def test_without_a_task_the_default_prompt_names_the_staged_copy_not_the_stem(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, file_fixture, eval_paths, task=None)

        (call,) = stub.calls
        assert staged_name(file_fixture) in flag_value(call["argv"], "-p")
        _assert_isolated(call, STEM, eval_paths)

    def test_each_call_gets_its_own_staging_tree(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, file_fixture, eval_paths)
        _dispatch(stub, file_fixture, eval_paths)

        first, second = stub.calls
        assert first["cwd"] != second["cwd"]

    def test_the_staging_tree_is_removed_after_the_call(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, file_fixture, eval_paths)
        _dispatch(stub, file_fixture, eval_paths)

        assert len(stub.calls) == 2
        assert [call["cwd"] for call in stub.calls if Path(call["cwd"]).exists()] == []


class TestArm:
    def test_the_agents_own_model_effort_tools_prompt_and_knowledge_dir_are_used(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(NATIVE)))

        _dispatch(stub, file_fixture, eval_paths)

        argv = stub.calls[0]["argv"]
        assert flag_value(argv, "--model") == "opus"
        assert flag_value(argv, "--effort") == "high"
        assert flag_value(argv, "--tools") == "Read,Grep"
        assert flag_value(argv, "--system-prompt").strip() == AGENT_BODY
        assert flag_value(argv, "--add-dir") == str(eval_paths.knowledge_dir)
        assert "--restricted" in argv
        assert "--settings" not in argv


# Per failure: the stub's behavior, the call's deadline, the class it maps to and
# the text `resolve_outcome` puts in the detail.
FAILURES = {
    "timeout": (
        {"sleep": STUB_RUN_SECONDS},
        EXPIRING_TIMEOUT_SECONDS,
        "timeout",
        "trial exceeded the time limit",
    ),
    "cli_error": (
        {"exit_code": 1, "stderr": "boom"},
        CALL_TIMEOUT_SECONDS,
        "dispatch_error",
        "exit code 1: boom",
    ),
    "tool_violation": (
        {"stdout": _stream(json.dumps(NATIVE), "Bash")},
        CALL_TIMEOUT_SECONDS,
        "dispatch_error",
        "tools outside the enabled set: Bash",
    ),
    "no_json": (
        {"stdout": _stream("I could not decide.")},
        CALL_TIMEOUT_SECONDS,
        "parse_failure",
        "no JSON object in the result text",
    ),
}


class TestFailureClasses:
    @pytest.mark.parametrize("failure", FAILURES)
    def test_each_failure_is_returned_as_its_class_with_no_native_output(
        self, failure, stub_dir, eval_paths, file_fixture
    ):
        behavior, timeout, expected_class, expected_detail = FAILURES[failure]
        stub = StubClaude(stub_dir, **behavior)

        result = _dispatch(stub, file_fixture, eval_paths, timeout=timeout)

        assert result.error_class == expected_class
        assert result.native is None
        assert expected_detail in result.detail

    def test_a_binary_that_cannot_start_is_a_dispatch_error(
        self, tmp_path, eval_paths, file_fixture
    ):
        result = dispatch.dispatch_pair(
            file_fixture,
            AGENT,
            TASK,
            str(tmp_path / "missing"),
            CALL_TIMEOUT_SECONDS,
            eval_paths,
        )

        assert result.error_class == "dispatch_error"
        assert result.native is None
        assert result.detail.startswith("exit code 127")

    def test_json_missing_contract_fields_passes_through_unchanged(
        self, stub_dir, eval_paths, file_fixture
    ):
        without_verdict = {"summary": "no verdict here"}
        stub = StubClaude(stub_dir, stdout=_stream(json.dumps(without_verdict)))

        result = _dispatch(stub, file_fixture, eval_paths)

        assert result.native == without_verdict
        assert result.error_class is None


class TestAgentThatCannotBeSetUp:
    def test_a_write_capable_agent_raises_and_nothing_runs(
        self, stub_dir, eval_paths, file_fixture
    ):
        write_agent_file(
            eval_paths.agents_dir, "writer", "Read, Edit", model="opus", effort="high"
        )
        stub = StubClaude(stub_dir)

        with pytest.raises(WriteCapableAgentError):
            _dispatch(stub, file_fixture, eval_paths, agent="writer")

        assert stub.calls == []

    def test_an_unknown_agent_raises_and_nothing_runs(
        self, stub_dir, eval_paths, file_fixture
    ):
        stub = StubClaude(stub_dir)

        with pytest.raises(UnknownAgentError):
            _dispatch(stub, file_fixture, eval_paths, agent="ghost")

        assert stub.calls == []

    def test_an_agent_without_a_model_raises_and_nothing_runs(
        self, stub_dir, eval_paths, file_fixture
    ):
        write_agent_file(eval_paths.agents_dir, "modelless", "Read", effort="high")
        stub = StubClaude(stub_dir)

        with pytest.raises(AgentFrontmatterError):
            _dispatch(stub, file_fixture, eval_paths, agent="modelless")

        assert stub.calls == []
