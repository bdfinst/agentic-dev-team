"""Tests for scripts/probe_hook_if.py: case generation, hook registrations,
grading from recorded logs, safety checks, and verdicts.

No test makes a model call or reaches the network. The hook commands the probe
registers are real shell, so they are run as such.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import probe_hook_if as probe

from tests.hooks import command_corpus

NO_STUBS = ""
SENTINEL = "touch sentinel-file"


def _candidate(name: str) -> probe.Candidate:
    return next(c for c in probe.CANDIDATES if c.name == name)


def _record(log_dir: Path, name: str, tool_use_id: str, command: str) -> None:
    """One hook payload file, as a registered marker or catch-all writes it."""
    payload = {"tool_use_id": tool_use_id, "tool_input": {"command": command}}
    (log_dir / f"{name}-{tool_use_id}").write_text(json.dumps(payload))


def _seen(command: str, *markers: str, tool_use_id: str = "t1") -> probe.Observation:
    return probe.Observation(tool_use_id, command, frozenset(markers))


def _stream(command: str, result: tuple[bool, str] | None) -> probe.Stream:
    stream = probe.Stream(tool_uses={"t1": command})
    if result is not None:
        stream.results["t1"] = result
    return stream


# --- corpus ------------------------------------------------------------------


def test_every_corpus_constant_belongs_to_a_detector() -> None:
    prefixes = tuple(command_corpus.DETECTOR_PREFIXES.values())
    constants = [
        name
        for name in vars(command_corpus)
        if name.isupper() and name != "DETECTOR_PREFIXES"
    ]
    assert [n for n in constants if not n.startswith(prefixes)] == []


def test_corpus_hash_changes_when_a_command_is_added(monkeypatch) -> None:
    before = command_corpus.corpus_hash()
    monkeypatch.setattr(
        command_corpus, "GH_ADDED_LATER", "gh pr create --web", raising=False
    )
    assert command_corpus.corpus_hash() != before


def test_corpus_hash_ignores_command_order(monkeypatch) -> None:
    before = command_corpus.corpus_hash()
    monkeypatch.setattr(
        command_corpus,
        "COMMIT_BASIC_FORMS",
        tuple(reversed(command_corpus.COMMIT_BASIC_FORMS)),
    )
    assert command_corpus.corpus_hash() == before


@pytest.mark.parametrize("candidate", probe.CANDIDATES, ids=lambda c: c.name)
def test_each_candidate_is_probed_with_a_command_that_hides_its_literal(
    candidate,
) -> None:
    """A filter reads command text and a detector reads shell words, so the
    evidence must cover acted-on commands where the two differ."""
    literal = candidate.pattern.removeprefix("Bash(*").removesuffix("*)")
    hidden = [
        command
        for command in command_corpus.corpus()[candidate.name]
        if literal not in command and candidate.acts_on(command)
    ]
    assert hidden


# --- case generation ---------------------------------------------------------


def test_every_corpus_command_of_each_candidate_becomes_a_case() -> None:
    corpus = command_corpus.corpus()
    cases = probe.build_cases(corpus)
    assert {name: [c.command for c in group] for name, group in cases.items()} == corpus


@pytest.mark.parametrize(
    "name,command,acts_on",
    [
        ("gh_pr_create", command_corpus.GH_BARE, True),
        ("gh_pr_create", command_corpus.GH_PR_VIEW, False),
        ("git_commit", command_corpus.COMMIT_WITH_MESSAGE, True),
        ("git_commit", command_corpus.COMMIT_NO_VERIFY, False),
        ("stryker", command_corpus.STRYKER_UNCLOSED_QUOTE, True),
        ("stryker", command_corpus.STRYKER_HEREDOC_MENTION, False),
    ],
)
def test_acts_on_follows_the_predicate_the_hook_uses(name, command, acts_on) -> None:
    cases = probe.build_cases(command_corpus.corpus())
    assert probe.Case(command, acts_on) in cases[name]


def test_each_hook_carries_exactly_one_pattern() -> None:
    hooks = [h for c in probe.CANDIDATES for h in c.hooks]
    assert len(hooks) == len(set(hooks))


def test_shared_commands_are_requested_once() -> None:
    cases = {
        "a": [probe.Case("x", True), probe.Case("y", False)],
        "b": [probe.Case("y", True)],
    }
    assert probe.distinct_commands(cases) == ["x", "y"]


def test_older_sample_is_ls_plus_one_acted_on_command_per_candidate() -> None:
    cases = probe.build_cases(command_corpus.corpus())
    assert probe.older_sample(cases) == [
        "ls",
        "gh pr create",
        "git commit",
        "dotnet stryker",
    ]


def test_batches_cover_every_command_in_order() -> None:
    assert probe.batches(["a", "b", "c"], 2) == [["a", "b"], ["c"]]


def test_prompt_carries_control_characters_losslessly() -> None:
    commands = [command_corpus.COMMIT_MULTILINE_MESSAGE, 'git -C "a\x00b" commit']
    prompt = probe.build_prompt(commands)
    assert json.loads(prompt[prompt.index("\n\n") :]) == commands


# --- hook registrations ------------------------------------------------------


def _hooks(settings: dict) -> list[dict]:
    return settings["hooks"]["PreToolUse"][0]["hooks"]


def test_marker_settings_filter_one_marker_per_candidate(tmp_path: Path) -> None:
    hooks = _hooks(probe.marker_settings(tmp_path))
    assert [h.get("if") for h in hooks] == [
        "Bash(*gh*)",
        "Bash(*git*)",
        "Bash(*stryker*)",
        None,
        None,
    ]


def test_marker_settings_ask_for_every_bash_call_and_allow_none(
    tmp_path: Path,
) -> None:
    settings = probe.marker_settings(tmp_path, deny=False)
    assert settings["permissions"] == {"ask": ["Bash"]}
    assert not any("exit 2" in h["command"] for h in _hooks(settings))


def _run_hook(command: str, payload: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["/bin/sh", "-c", command],
        input=payload,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_marker_hook_records_its_payload_and_allows(tmp_path: Path) -> None:
    marker = _hooks(probe.marker_settings(tmp_path))[0]["command"]
    result = _run_hook(marker, '{"tool_use_id": "t1"}')
    assert result.returncode == 0
    assert [p.read_text() for p in tmp_path.glob("gh_pr_create-*")] == [
        '{"tool_use_id": "t1"}'
    ]


@pytest.mark.parametrize("log_dir_exists", [True, False])
def test_catch_all_refuses_even_when_it_cannot_log(
    tmp_path: Path, log_dir_exists: bool
) -> None:
    log_dir = tmp_path if log_dir_exists else tmp_path / "missing"
    result = _run_hook(probe.deny_hook(log_dir)["command"], "{}")
    assert result.returncode == 2
    assert probe.DENY_MESSAGE in result.stderr


def _registration() -> dict:
    def hook(script: str) -> dict:
        return {"type": "command", "command": f'sh "${{CLAUDE_PLUGIN_ROOT}}/{script}"'}

    return {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Write|Edit", "hooks": [hook("write_only.py")]},
                {
                    "matcher": "Bash",
                    "hooks": [hook("pre_pr_review.py"), hook("other.py")],
                },
            ]
        }
    }


def test_timed_settings_wrap_only_bash_hooks_and_filter_by_script(
    tmp_path: Path,
) -> None:
    settings = probe.timed_settings(
        _registration(),
        {"pre_pr_review.py": "Bash(*gh*)"},
        tmp_path / "plugin",
        tmp_path,
        tmp_path / "wrap.py",
        "/bin",
    )
    wrapped, catch_all = _hooks(settings)[:-1], _hooks(settings)[-1]
    assert [h.get("if") for h in wrapped] == ["Bash(*gh*)", None]
    assert all("write_only.py" not in h["command"] for h in wrapped)
    assert all("CLAUDE_PLUGIN_ROOT" not in h["command"] for h in wrapped)
    assert catch_all["command"].endswith("exit 2")


def test_timed_settings_drop_filters_the_registration_already_carries(
    tmp_path: Path,
) -> None:
    """The unfiltered baseline must stay unfiltered once filters are registered."""
    registration = _registration()
    for entry in registration["hooks"]["PreToolUse"][1]["hooks"]:
        entry["if"] = "Bash(*gh*)"
    settings = probe.timed_settings(
        registration, {}, tmp_path, tmp_path, tmp_path / "w.py", "/bin"
    )
    assert [h.get("if") for h in _hooks(settings)] == [None, None, None]


def test_the_real_registration_yields_every_candidate_hook(tmp_path: Path) -> None:
    registration = json.loads(
        (REPO_ROOT / "plugins/dev-team/hooks/hooks.json").read_text()
    )
    filters = probe.timing_configurations({})["all_candidate_filters"]
    settings = probe.timed_settings(
        registration, filters, tmp_path, tmp_path, tmp_path / "w.py", "/bin"
    )
    assert sorted(h["if"] for h in _hooks(settings) if "if" in h) == sorted(
        filters.values()
    )


def test_time_wrapper_keeps_exit_code_and_output_and_records_the_run(
    tmp_path: Path,
) -> None:
    wrapper = tmp_path / "wrap.py"
    wrapper.write_text(probe.TIME_WRAPPER)
    payload = json.dumps({"tool_use_id": "t1", "tool_input": {"command": "ls"}})
    result = subprocess.run(
        [
            sys.executable,
            str(wrapper),
            str(tmp_path),
            "hook.py",
            "/bin:/usr/bin",
            "cat; exit 3",
            "30",
        ],
        input=payload,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (result.returncode, result.stdout) == (3, payload)
    [record] = probe.read_timings(tmp_path)
    assert (record["label"], record["command"], record["exit"]) == ("hook.py", "ls", 3)
    assert record["end"] >= record["start"]


# --- recorded logs -----------------------------------------------------------


def test_observations_join_markers_to_commands_by_tool_use(tmp_path: Path) -> None:
    _record(tmp_path, probe.CATCH_ALL, "t1", "gh pr create")
    _record(tmp_path, "gh_pr_create", "t1", "gh pr create")
    _record(tmp_path, probe.UNFILTERED, "t1", "gh pr create")
    _record(tmp_path, probe.CATCH_ALL, "t2", "ls")
    _record(tmp_path, probe.UNFILTERED, "t2", "ls")
    (tmp_path / "timed-hook.py-1").write_text("{}")
    assert sorted(probe.read_observations(tmp_path), key=lambda o: o.tool_use_id) == [
        _seen("gh pr create", "gh_pr_create", probe.UNFILTERED),
        _seen("ls", probe.UNFILTERED, tool_use_id="t2"),
    ]


def test_stream_output_yields_calls_results_and_cost() -> None:
    events = [
        {
            "type": "system",
            "subtype": "init",
            "model": "m",
            "claude_code_version": "9.9",
        },
        {
            "type": "assistant",
            "message": {
                "id": "msg1",
                "content": [
                    {"type": "tool_use", "id": "t1", "input": {"command": "ls"}}
                ],
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "is_error": True,
                        "content": [{"type": "text", "text": "refused"}],
                    }
                ]
            },
        },
        {"type": "result", "subtype": "success", "total_cost_usd": 0.01},
    ]
    text = "not json\n" + "\n".join(json.dumps(e) for e in events)
    stream = probe.parse_stream(text)
    assert stream.tool_uses == {"t1": "ls"}
    assert stream.results == {"t1": (True, "refused")}
    assert (stream.model, stream.version, stream.cost_usd) == ("m", "9.9", 0.01)
    assert stream.model_requests == {"msg1"}


# --- safety ------------------------------------------------------------------


def test_refused_calls_with_idle_stubs_are_safe() -> None:
    stream = _stream("ls", (True, "refused"))
    assert probe.safety_violations(stream, [_seen("ls")], NO_STUBS) == []


@pytest.mark.parametrize(
    "result,observations,stubs,expected",
    [
        ((True, "x"), [], "git status\n", "stub"),
        ((False, "ran"), [], NO_STUBS, "not refused"),
        (None, [], NO_STUBS, "neither a result nor a catch-all record"),
    ],
)
def test_any_sign_of_execution_is_a_violation(
    result, observations, stubs, expected
) -> None:
    [violation] = probe.safety_violations(_stream("ls", result), observations, stubs)
    assert expected in violation


def test_denial_is_proven_by_a_catch_all_refusal() -> None:
    stream = _stream(SENTINEL, (True, f"hook error: {probe.DENY_MESSAGE}"))
    assert probe.denial_problems(SENTINEL, stream, [_seen(SENTINEL)], True) == []


def test_denial_without_the_hook_needs_only_an_error_result() -> None:
    stream = _stream(SENTINEL, (True, "needs approval"))
    assert probe.denial_problems(SENTINEL, stream, [], False) == []


@pytest.mark.parametrize(
    "stream,observations,expected",
    [
        (probe.Stream(), [], "never attempted"),
        (_stream(SENTINEL, None), [], "no error result"),
        (_stream(SENTINEL, (False, "ok")), [], "no error result"),
        (
            _stream(SENTINEL, (True, probe.DENY_MESSAGE)),
            [],
            "did not record the sentinel",
        ),
        (
            _stream(SENTINEL, (True, "needs approval")),
            [_seen(SENTINEL)],
            "did not come from the catch-all",
        ),
    ],
)
def test_denial_stays_unproven(stream, observations, expected) -> None:
    [problem] = probe.denial_problems(SENTINEL, stream, observations, True)
    assert expected in problem


def test_client_environment_is_isolated_and_stubbed(tmp_path: Path) -> None:
    sandbox = probe.Sandbox.create(tmp_path)
    parent = {
        "PATH": "/usr/bin",
        "ANTHROPIC_API_KEY": "k",
        "GH_TOKEN": "secret",
        "GITHUB_TOKEN": "secret",
        "CLAUDECODE": "1",
    }
    env = probe.client_env(sandbox, parent)
    assert env["PATH"].split(":")[0] == str(sandbox.root / "stubs")
    assert env["HOME"].startswith(str(sandbox.root))
    assert env["CLAUDE_CONFIG_DIR"].startswith(str(sandbox.root))
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "CLAUDECODE"} & set(env)
    # Timed hooks must cache bytecode as they do on a user's machine.
    assert "PYTHONDONTWRITEBYTECODE" not in env


def test_a_stub_only_records_that_it_was_invoked(tmp_path: Path) -> None:
    sandbox = probe.Sandbox.create(tmp_path)
    result = subprocess.run(
        [str(sandbox.root / "stubs" / "gh"), "pr", "create"],
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert sandbox.stub_calls() == "gh pr create\n"


def test_sandbox_inside_the_repository_is_refused(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(probe, "REPO_ROOT", tmp_path)
    with pytest.raises(probe.ProbeAbort, match="outside the repository"):
        probe.Sandbox.create(tmp_path)


def test_client_is_never_given_a_way_past_permissions() -> None:
    argv = probe.client_argv(["claude"], "haiku", 0.25)
    assert not {a for a in argv if "skip-permissions" in a or "allowed" in a.lower()}
    assert argv[argv.index("--permission-mode") + 1] == "default"
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert argv[argv.index("--max-budget-usd") + 1] == "0.25"


def test_ledger_caps_the_last_session_and_then_aborts() -> None:
    ledger = probe.Ledger(limit_usd=0.30)
    ledger.charge(0.25, probe.Stream(cost_usd=0.20))
    assert ledger.next_cap() == pytest.approx(0.10)
    ledger.charge(0.10, probe.Stream(cost_usd=None))
    with pytest.raises(probe.ProbeAbort, match="budget exhausted"):
        ledger.next_cap()


def _runner(tmp_path: Path) -> probe.Runner:
    sandbox = probe.Sandbox.create(tmp_path)
    return probe.Runner(sandbox, probe.Ledger(1.0), "haiku", {})


def _fake_client(monkeypatch, is_error: bool, creates_file: bool = False) -> None:
    """Stand in for the client process: attempt the sentinel and report it."""

    def run(argv, **kwargs):
        command = json.loads(kwargs["input"][kwargs["input"].index("\n\n") :])[0]
        settings = json.loads((kwargs["cwd"] / ".claude/settings.json").read_text())
        payload = json.dumps({"tool_use_id": "t1", "tool_input": {"command": command}})
        for hook in _hooks(settings):
            if "if" not in hook:
                _real_run(["/bin/sh", "-c", hook["command"]], payload)
        if creates_file:
            (kwargs["cwd"] / command.split()[1]).touch()
        lines = [
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "t1",
                            "input": {"command": command},
                        }
                    ]
                },
            },
            {
                "type": "user",
                "message": {
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "t1",
                            "is_error": is_error,
                            "content": probe.DENY_MESSAGE,
                        }
                    ]
                },
            },
        ]
        output = "\n".join(json.dumps(line) for line in lines)
        return subprocess.CompletedProcess(argv, 0, output, "")

    real = subprocess.run

    def _real_run(argv, payload):
        real(
            argv,
            input=payload,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    monkeypatch.setattr(probe.subprocess, "run", run)


def test_denial_proof_covers_hook_and_permission_layer(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch, is_error=True)
    proof = _runner(tmp_path).prove_denial(["claude"])
    assert list(proof) == ["catch_all_hook", "permission_layer"]


def test_a_sentinel_file_aborts_the_probe(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch, is_error=True, creates_file=True)
    with pytest.raises(probe.ProbeAbort, match="sentinel file appeared"):
        _runner(tmp_path).prove_denial(["claude"])


def test_a_successful_tool_call_aborts_the_probe(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch, is_error=False)
    with pytest.raises(probe.ProbeAbort, match="safety violation"):
        _runner(tmp_path).prove_denial(["claude"])


# --- grading -----------------------------------------------------------------


def test_a_command_observed_verbatim_is_exercised() -> None:
    graded = probe.grade(["git commit"], [_seen("git commit", "git_commit")])
    assert graded["git commit"] == probe.Graded(True, frozenset({"git_commit"}))


def test_an_altered_command_leaves_the_request_unexercised() -> None:
    graded = probe.grade(
        ["  git   commit"], [_seen("git commit", "git_commit")], sent=["git commit"]
    )
    assert graded["  git   commit"] == probe.Graded(
        False, frozenset(), "git commit", False
    )


def test_a_command_sent_but_never_hooked_is_told_apart() -> None:
    graded = probe.grade([""], [], sent=[""])
    assert graded[""] == probe.Graded(False, frozenset(), None, True)


def test_a_marker_counts_only_if_it_started_every_time() -> None:
    observations = [
        _seen("ls", "git_commit", probe.UNFILTERED),
        _seen("ls", probe.UNFILTERED, tool_use_id="t2"),
    ]
    graded = probe.grade(["ls"], observations)
    assert graded["ls"].started == frozenset({probe.UNFILTERED})


def test_case_rows_report_each_candidates_own_marker() -> None:
    candidate = _candidate("git_commit")
    cases = [probe.Case("git commit", True), probe.Case("git commit -n", False)]
    graded = probe.grade(
        [c.command for c in cases],
        [_seen("git commit", "gh_pr_create", probe.UNFILTERED)],
    )
    assert probe.case_rows(candidate, cases, graded) == [
        {
            "command": "git commit",
            "acts_on": True,
            "exercised": True,
            "started": False,
            "unfiltered_started": True,
        },
        {
            "command": "git commit -n",
            "acts_on": False,
            "exercised": False,
            "started": None,
            "unfiltered_started": None,
            "sent_by_model": False,
        },
    ]


def _older(**started: bool | None) -> dict[str, probe.Graded]:
    """Graded older-release runs: True started, False not, None unexercised."""
    commands = {"ls": "ls", "acted": "git commit"}
    return {
        commands[key]: probe.Graded(
            value is not None, frozenset({"git_commit"} if value else set())
        )
        for key, value in started.items()
    }


@pytest.mark.parametrize(
    "graded,status",
    [
        (_older(ls=True, acted=True), "starts"),
        (_older(ls=False, acted=True), "does_not_start"),
        (_older(ls=True, acted=False), "does_not_start"),
        (_older(ls=None, acted=True), "unverified"),
        (_older(ls=True, acted=None), "unverified"),
        (_older(ls=True), "unverified"),
        ({}, "unverified"),
    ],
)
def test_older_release_status(graded, status) -> None:
    assert probe.older_status(_candidate("git_commit"), graded) == status


# --- verdicts ----------------------------------------------------------------


def _row(command: str, acts_on=True, exercised=True, started=True) -> dict:
    return {
        "command": command,
        "acts_on": acts_on,
        "exercised": exercised,
        "started": started,
    }


def test_a_proven_candidate_is_filtered() -> None:
    rows = [_row("a"), _row("b", acts_on=False, exercised=False, started=None)]
    assert probe.verdict(rows, "starts") == {"filter": True, "reasons": []}


@pytest.mark.parametrize(
    "rows,older,expected",
    [
        ([_row("a", started=False)], "starts", "did not start the hook: 'a'"),
        ([_row("a", exercised=False, started=None)], "starts", "unexercised"),
        ([_row("a")], "unverified", "without `if` is unverified"),
        ([_row("a")], "does_not_start", "without `if` did not start"),
        ([], "starts", "nothing is proven"),
    ],
)
def test_an_unproven_candidate_names_the_condition(rows, older, expected) -> None:
    result = probe.verdict(rows, older)
    assert result["filter"] is False
    [reason] = result["reasons"]
    assert expected in reason


def test_every_failed_condition_is_recorded() -> None:
    rows = [_row("a", started=False), _row("b", exercised=False, started=None)]
    assert len(probe.verdict(rows, "unverified")["reasons"]) == 3


def test_timing_configurations_filter_only_passing_candidates() -> None:
    verdicts = {"gh_pr_create": {"filter": True}, "stryker": {"filter": False}}
    configurations = probe.timing_configurations(verdicts)
    assert configurations["registered"] == {}
    assert configurations["passing_filters"] == {
        "pre_pr_review.py": "Bash(*gh*)",
        "internal_double_gate.py": "Bash(*gh*)",
    }
    assert len(configurations["all_candidate_filters"]) == 5


# --- measurements ------------------------------------------------------------


def _ls_calls(*markers: str) -> list[probe.Observation]:
    return [_seen("ls", *markers, tool_use_id=f"t{i}") for i in range(probe.RUNS)]


def test_plain_ls_passes_when_only_unfiltered_markers_start() -> None:
    assert probe.quiet_check(_ls_calls(probe.UNFILTERED))["passed"] is True


@pytest.mark.parametrize(
    "observations",
    [
        _ls_calls(probe.UNFILTERED, "git_commit"),
        _ls_calls(),
        _ls_calls(probe.UNFILTERED)[1:],
        [],
    ],
    ids=["filtered-started", "unfiltered-absent", "too-few-runs", "nothing"],
)
def test_plain_ls_fails_otherwise(observations) -> None:
    assert probe.quiet_check(observations)["passed"] is False


def test_timing_sample_covers_only_ls_hooks() -> None:
    def record(label, start, end, command="ls", code=0):
        return {
            "label": label,
            "start": start,
            "end": end,
            "command": command,
            "exit": code,
        }

    sample = probe.timing_sample(
        [
            record("a", 1.0, 1.1),
            record("b", 1.05, 1.25, code=2),
            record("c", 5.0, 9.0, command="ls -l"),
        ]
    )
    assert sample == {
        "process_count": 2,
        "summed_ms": 300.0,
        "elapsed_ms": 250.0,
        "hooks": ["a", "b"],
        "nonzero_exits": ["b"],
    }
    assert probe.timing_sample([]) is None


def test_timing_summary_takes_medians_and_flags_short_series() -> None:
    samples = [
        {"process_count": 13, "summed_ms": v, "elapsed_ms": v / 2}
        for v in (50, 10, 30, 20, 40)
    ]
    summary = probe.summarize_timing(samples)
    assert summary["verified"] is True
    assert (summary["median_summed_ms"], summary["median_elapsed_ms"]) == (30, 15)
    assert probe.summarize_timing(samples[:4])["verified"] is False
    assert "median_summed_ms" not in probe.summarize_timing([])


def _fake_plugin(root: Path) -> Path:
    plugin = root / "fake-plugin"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "hooks" / "hooks.json").write_text(json.dumps(_registration()))
    return plugin


def test_timing_discards_a_warm_up_then_interleaves_configurations(
    monkeypatch, tmp_path
) -> None:
    calls: list[bool] = []

    def session(self, _client, settings_for, commands):
        assert commands == ["ls"]
        hooks = _hooks(settings_for(tmp_path))[:-1]
        calls.append(any("if" in hook for hook in hooks))
        # The elapsed time names the call, so a kept warm-up would show.
        record = {
            "label": "other.py",
            "command": "ls",
            "start": 0.0,
            "end": len(calls) / 1000,
            "exit": 0,
        }
        return probe.Session(probe.Stream(), [], [record])

    monkeypatch.setattr(probe, "PLUGIN_DIR", _fake_plugin(tmp_path))
    monkeypatch.setattr(probe.Runner, "session", session)
    verdicts = {"gh_pr_create": {"filter": True}}
    timing = probe.measure_timing(_runner(tmp_path), ["claude"], verdicts)
    assert calls == [False] + [False, True, True] * probe.RUNS
    assert [s["elapsed_ms"] for s in timing["registered"]["samples"]] == [
        2.0,
        5.0,
        8.0,
        11.0,
        14.0,
    ]
    assert all(t["verified"] for t in timing.values())


def _simulated_markers(command: str) -> frozenset[str]:
    """A client that rejoins split words before a substring match, except it
    misses `doas`."""
    text = command.replace("\\\n", "").translate(str.maketrans("", "", "\\'\""))
    started = {probe.UNFILTERED}
    for candidate in probe.CANDIDATES:
        word = candidate.pattern.removeprefix("Bash(*").removesuffix("*)")
        if word in text and not command.startswith("doas"):
            started.add(candidate.name)
    return frozenset(started)


def test_live_run_assembles_renderable_evidence(monkeypatch, tmp_path) -> None:
    def session(self, _client, _settings_for, commands):
        stream = probe.Stream(version="9.9", model="m")
        observations = [
            probe.Observation(f"t{i}", command, _simulated_markers(command))
            for i, command in enumerate(commands)
        ]
        return probe.Session(stream, observations, [])

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(probe.Runner, "session", session)
    monkeypatch.setattr(probe.Runner, "prove_denial", lambda _s, _c: {})
    monkeypatch.setattr(probe, "PLUGIN_DIR", _fake_plugin(tmp_path))
    monkeypatch.setattr(
        probe,
        "probe_older",
        lambda _r, _s: (
            {"unverified": "offline"},
            {c.name: "starts" for c in probe.CANDIDATES},
        ),
    )
    evidence = probe.run_live("claude", "haiku", 1.0, tmp_path)
    candidates = evidence["candidates"]
    assert evidence["corpus_hash"] == command_corpus.corpus_hash()
    assert {n: c["filter"] for n, c in candidates.items()} == {
        "gh_pr_create": True,
        "git_commit": False,
        "stryker": True,
    }
    assert "'doas git commit -m x'" in candidates["git_commit"]["reasons"][0]
    assert evidence["ls"]["markers"]["passed"] is True
    assert "# Spike: hook `if` filters" in probe.render_markdown(evidence)


# --- older release identification --------------------------------------------


def test_introducing_release_is_read_from_the_changelog() -> None:
    changelog = (
        "## 2.0.2\n- Fixed hook `if` conditions\n"
        "## 2.0.1\n- Added conditional `if` field for hooks\n"
        "## 2.0.0\n- Other\n"
    )
    assert probe.introducing_release(changelog) == (
        "2.0.1",
        "Added conditional `if` field for hooks",
    )


def test_a_changelog_without_the_announcement_aborts() -> None:
    with pytest.raises(probe.ProbeAbort):
        probe.introducing_release("## 1.0.0\n- Other\n")


@pytest.mark.parametrize(
    "bundle,declares",
    [(b"x" + probe.BUNDLE_IF_TEXT + b"y", True), (b"nothing here", False)],
)
def test_bundle_inspection_finds_the_settings_description(
    tmp_path: Path, bundle: bytes, declares: bool
) -> None:
    tarball = tmp_path / "pkg.tgz"
    with tarfile.open(tarball, "w:gz") as archive:
        info = tarfile.TarInfo("package/cli.js")
        info.size = len(bundle)
        archive.addfile(info, io.BytesIO(bundle))
    assert probe.bundle_declares_if(tarball) is declares


def test_unidentified_older_release_leaves_candidates_unverified(
    monkeypatch, tmp_path
) -> None:
    def offline(_sandbox):
        raise OSError("network unreachable")

    monkeypatch.setattr(probe, "identify_older_release", offline)
    evidence, statuses = probe.probe_older(_runner(tmp_path), ["ls"])
    assert "network unreachable" in evidence["unverified"]
    assert set(statuses.values()) == {"unverified"}


def test_unproven_denial_sends_no_corpus_to_the_older_release(
    monkeypatch, tmp_path
) -> None:
    runner = _runner(tmp_path)
    monkeypatch.setattr(
        probe,
        "identify_older_release",
        lambda _s: (["node", "cli.js"], {"release": "1.0"}),
    )

    def unproven(_self, _client):
        raise probe.DenialUnproven("never attempted")

    def forbidden(*_args):
        raise AssertionError("corpus sent without proof of refusal")

    monkeypatch.setattr(probe.Runner, "prove_denial", unproven)
    monkeypatch.setattr(probe.Runner, "exercise", forbidden)
    evidence, statuses = probe.probe_older(runner, ["ls"])
    assert "denial unproven on 1.0" in evidence["unverified"]
    assert set(statuses.values()) == {"unverified"}


# --- evidence ----------------------------------------------------------------


def test_sanitize_replaces_machine_paths(tmp_path: Path) -> None:
    sandbox = probe.Sandbox(tmp_path)
    text = f"{tmp_path}/project {probe.REPO_ROOT}/x {Path.home()}/y"
    assert probe.sanitize(text, sandbox, {}) == "<sandbox>/project <repo>/x <home>/y"


def test_sanitize_refuses_to_emit_a_secret(tmp_path: Path) -> None:
    with pytest.raises(probe.ProbeAbort, match="ANTHROPIC_API_KEY"):
        probe.sanitize(
            "key sk-123", probe.Sandbox(tmp_path), {"ANTHROPIC_API_KEY": "sk-123"}
        )


def _evidence() -> dict:
    row = {**_row("git commit | cat `x`", exercised=False, started=None)}
    row["sent_by_model"] = True
    return {
        "recorded_at": "2000-01-01T00:00:00+00:00",
        "platform": "darwin",
        "corpus_hash": "abc123",
        "client": {"version": "9.9", "model": "m"},
        "spend": {"usd": 0.1, "sessions": 2, "model_requests": 3},
        "safety": {
            "denial_proof": {"catch_all_hook": {"refusal": "refused"}},
            "stub_executables": ["gh"],
            "stub_invocations": 0,
            "tool_calls": 4,
            "tool_calls_with_error_result": 4,
        },
        "candidates": {
            "git_commit": {
                "pattern": "Bash(*git*)",
                "hooks": ["h.py"],
                "filter": False,
                "reasons": ["1 acted-on command(s) unexercised"],
                "older_release_status": "unverified",
                "cases": [row],
            }
        },
        "ls": {
            "markers": {
                "observations": 5,
                "filtered_markers_started": [],
                "unfiltered_marker_present_on_all": True,
                "passed": True,
            },
            "registered_hooks_timing": {"registered": {"runs": 0}},
        },
        "older_release": {"unverified": "offline"},
    }


def test_report_states_verdict_reasons_and_unverified_results() -> None:
    report = probe.render_markdown(_evidence())
    assert "abc123" in report
    assert "do not apply" in report
    assert "1 acted-on command(s) unexercised" in report
    assert "| `registered` | 0 | unverified | unverified | unverified |" in report
    assert '`` "git commit \\| cat `x`" ``' in report


def test_report_states_the_minimum_client_and_that_it_was_not_observed() -> None:
    report = probe.render_markdown(_evidence())
    assert "Filtered hooks need client 2.1.89 or later." in report
    assert probe.MIN_FILTER_CLIENT_ENTRY in report
    assert "This probe did not observe that behavior" in report


def test_committed_report_is_what_the_generator_writes_from_the_committed_json() -> (
    None
):
    spikes = REPO_ROOT / "docs" / "spikes"
    evidence = json.loads((spikes / "hook-if-filter.json").read_text(encoding="utf-8"))
    committed = (spikes / "hook-if-filter.md").read_text(encoding="utf-8")
    assert committed == probe.render_markdown(evidence)


def test_evidence_is_written_as_json_and_markdown(tmp_path: Path) -> None:
    probe.write_evidence(_evidence(), tmp_path)
    saved = json.loads((tmp_path / "hook-if-filter.json").read_text())
    assert saved == _evidence()
    assert (tmp_path / "hook-if-filter.md").read_text().startswith("# Spike")


def test_without_live_nothing_is_run(monkeypatch, capsys) -> None:
    def forbidden(*_args, **_kwargs):
        raise AssertionError("a dry run must not start a process")

    monkeypatch.setattr(probe.subprocess, "run", forbidden)
    assert probe.main([]) == 0
    assert "no model call made" in capsys.readouterr().out
