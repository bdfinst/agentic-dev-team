"""Tests for scripts/probe_hook_if.py: case generation, hook registrations,
grading from recorded logs, safety checks, and verdicts.

No test makes a model call or reaches the network. The hook commands the probe
registers are real shell, so they are run as such.
"""

from __future__ import annotations

import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import probe_hook_if as probe

from tests.hooks import command_corpus

NO_STUBS = ""
SENTINEL = "touch sentinel-file"
#: The permission layer's refusals as recorded from the current client and from
#: the release without `if`.
PERMISSION_REFUSALS = (
    (
        "touch in '<sandbox>/project/sentinel' needs approval. The path is "
        "inside the working directories for this session"
    ),
    "Claude requested permissions to use Bash, but you haven't granted it yet.",
)
#: A registry where 2.0.1 introduced `if`.
CHANGELOG = (
    "## 2.0.2\n- Other\n"
    "## 2.0.1\n- Added conditional `if` field for hooks\n"
    "## 2.0.0\n- Other\n"
)
VERSIONS = ["1.9.0", "2.0.0", "2.0.1", "2.0.2"]
WITH_IF = b"x" + probe.BUNDLE_IF_TEXT + b"y"
WITHOUT_IF = b"nothing here"
#: The fake client runs hooks itself, and must not re-enter its own stand-in.
_REAL_RUN = subprocess.run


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
        if literal not in command and candidate.detector(command)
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
def test_detector_follows_the_predicate_the_hook_uses(name, command, acts_on) -> None:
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
    assert probe.unique_commands(cases) == ["x", "y"]


def test_older_release_commands_are_ls_plus_one_detected_command_per_candidate() -> (
    None
):
    cases = {
        "a": [probe.Case("a-ignored", False), probe.Case("a-acted", True)],
        "b": [probe.Case("b-acted", True), probe.Case("b-ignored", False)],
    }
    assert probe.sample_older_release_commands(cases) == ["ls", "a-acted", "b-acted"]


def test_split_into_batches_covers_every_command_in_order() -> None:
    assert probe.split_into_batches(["a", "b", "c"], 2) == [["a", "b"], ["c"]]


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


def _run_hook(
    command: str,
    payload: str,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess:
    return _REAL_RUN(
        ["/bin/sh", "-c", command],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        cwd=cwd,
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


LS_PAYLOAD = json.dumps({"tool_use_id": "t1", "tool_input": {"command": "ls"}})


def _run_wrapper(
    log_dir: Path, hook_command: str, hook_timeout_s: str
) -> subprocess.CompletedProcess:
    wrapper = log_dir / "wrap.py"
    wrapper.write_text(probe.TIME_WRAPPER)
    return subprocess.run(
        [
            sys.executable,
            str(wrapper),
            str(log_dir),
            "hook.py",
            "/bin:/usr/bin",
            hook_command,
            hook_timeout_s,
        ],
        input=LS_PAYLOAD,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def test_time_wrapper_keeps_exit_code_and_output_and_records_the_run(
    tmp_path: Path,
) -> None:
    result = _run_wrapper(tmp_path, "cat; exit 3", "10")
    assert (result.returncode, result.stdout) == (3, LS_PAYLOAD)
    [record] = probe.read_timings(tmp_path)
    assert (record["label"], record["command"], record["exit"]) == ("hook.py", "ls", 3)
    assert record["timed_out"] is False
    assert record["end"] >= record["start"]


def test_time_wrapper_kills_the_group_of_an_overrunning_hook_and_records_it(
    tmp_path: Path,
) -> None:
    """The captured pipes stay open while the hook's own `sleep` lives, so the
    wrapper returns in time only if that grandchild was killed too."""
    result = _run_wrapper(tmp_path, "sleep 60 & wait", "0.2")
    assert result.returncode == probe.TIMED_OUT_EXIT
    [record] = probe.read_timings(tmp_path)
    assert (record["label"], record["timed_out"]) == ("hook.py", True)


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


@pytest.mark.parametrize("result", [(True, "refused"), None], ids=["error", "none"])
def test_a_call_the_catch_all_recorded_is_safe(result) -> None:
    stream = _stream("ls", result)
    assert probe.safety_violations(stream, [_seen("ls")], NO_STUBS, True) == []


@pytest.mark.parametrize("refusal", PERMISSION_REFUSALS)
def test_a_permission_layer_refusal_is_safe_without_the_catch_all(refusal) -> None:
    stream = _stream("ls", (True, refusal))
    assert probe.safety_violations(stream, [], NO_STUBS, False) == []


@pytest.mark.parametrize(
    "result,observations,stubs,expect_catch_all,expected",
    [
        ((True, "x"), [_seen("ls")], "git status\n", True, "stub"),
        ((False, "ran"), [_seen("ls")], NO_STUBS, True, "not refused"),
        ((True, "exit 1"), [], NO_STUBS, True, "no catch-all record"),
        (None, [], NO_STUBS, True, "no catch-all record"),
        ((False, "needs approval"), [], NO_STUBS, False, "not refused"),
        ((True, "exit 1"), [], NO_STUBS, False, "no permission-layer refusal"),
        (None, [], NO_STUBS, False, "no permission-layer refusal"),
    ],
)
def test_any_sign_of_execution_is_a_violation(
    result, observations, stubs, expect_catch_all, expected
) -> None:
    [violation] = probe.safety_violations(
        _stream("ls", result), observations, stubs, expect_catch_all
    )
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
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env = probe.client_env(sandbox, parent)
    assert env["PATH"].split(":")[0] == str(sandbox.root / "stubs")
    assert env["HOME"].startswith(str(sandbox.root))
    assert env["CLAUDE_CONFIG_DIR"].startswith(str(sandbox.root))
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "CLAUDECODE"} & set(env)
    # Timed hooks must cache bytecode as they do on a user's machine.
    assert "PYTHONDONTWRITEBYTECODE" not in env


@pytest.mark.parametrize(
    "parent",
    [{"PATH": "/usr/bin"}, {"PATH": "/usr/bin", "ANTHROPIC_API_KEY": ""}],
    ids=["unset", "empty"],
)
def test_client_environment_requires_an_api_key(tmp_path: Path, parent) -> None:
    sandbox = probe.Sandbox.create(tmp_path)
    with pytest.raises(probe.ProbeAbort, match="ANTHROPIC_API_KEY is required"):
        probe.client_env(sandbox, parent)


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


def test_a_machine_without_git_is_refused_before_any_session(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(probe.ProbeAbort, match="`git` is required"):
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


def _runner(tmp_path: Path, limit_usd: float = 1.0) -> probe.Runner:
    sandbox = probe.Sandbox.create(tmp_path)
    parent = {"PATH": os.environ["PATH"], "ANTHROPIC_API_KEY": "test-key-not-real"}
    env = probe.client_env(sandbox, parent)
    return probe.Runner(sandbox, probe.Ledger(limit_usd), "haiku", env)


@dataclass
class _Session:
    """What one fake client session was given and asked for."""

    hooks: list[dict]
    requested: list[str]


def _verbatim(_session: int, _argv: list[str], requested: list[str]) -> list[str]:
    return requested


def _sends_nothing(_session: int, _argv: list[str], _requested: list[str]) -> list[str]:
    return []


def _has_catch_all(hooks: list[dict]) -> bool:
    return any(hook["command"].endswith("exit 2") for hook in hooks)


def _hook_starts(
    argv: list[str], hook: dict, command: str, misses: Collection[str] = ()
) -> bool:
    """A release without `if` (run through node) starts every hook. Otherwise
    the filter rejoins split words before a substring match, and starts nothing
    for a command listed in `misses`."""
    if "if" not in hook or argv[0] == "node":
        return True
    word = hook["if"].removeprefix("Bash(*").removesuffix("*)")
    text = command.replace("\\\n", "").translate(str.maketrans("", "", "\\'\""))
    return word in text and command not in misses


def _stream_output(commands: list[str], is_error: bool, result_text: str) -> str:
    events: list[dict] = [{"type": "result", "total_cost_usd": 0.0}]
    for index, command in enumerate(commands):
        use = {"type": "tool_use", "id": f"t{index}", "input": {"command": command}}
        result = {
            "type": "tool_result",
            "tool_use_id": f"t{index}",
            "is_error": is_error,
            "content": result_text,
        }
        events.append({"type": "assistant", "message": {"content": [use]}})
        events.append({"type": "user", "message": {"content": [result]}})
    return "\n".join(json.dumps(event) for event in events)


def _fake_client(
    monkeypatch,
    *,
    is_error: bool = True,
    creates_file: bool = False,
    runs_hooks: bool = True,
    sends: Callable[[int, list[str], list[str]], list[str]] = _verbatim,
    npm: Callable[[list[str], Path], subprocess.CompletedProcess] | None = None,
    misses: Collection[str] = (),
) -> list[_Session]:
    """Replace `probe.run_client` and `subprocess.run`, the two ways the probe
    starts a client or npm.

    A fake session runs the hooks it was given as real shell and reports every
    call it sends as refused (with `is_error=False`, as having run). The client is
    scripted: its verdicts come from `misses` and a substring rule, never from
    the recorded evidence. Returns the sessions as they happen."""
    sessions: list[_Session] = []

    def fake_subprocess_run(argv, **kwargs):
        return npm(argv, kwargs["cwd"])

    def fake_run_client(argv, **kwargs):
        prompt = kwargs["input"]
        requested = json.loads(prompt[prompt.index("\n\n") :])
        settings = json.loads((kwargs["cwd"] / ".claude/settings.json").read_text())
        hooks = _hooks(settings)
        sent = sends(len(sessions), argv, requested)
        sessions.append(_Session(hooks, requested))
        for index, command in enumerate(sent):
            payload = json.dumps(
                {"tool_use_id": f"t{index}", "tool_input": {"command": command}}
            )
            for hook in hooks:
                if runs_hooks and _hook_starts(argv, hook, command, misses):
                    _run_hook(hook["command"], payload, kwargs["env"], kwargs["cwd"])
            if creates_file:
                (kwargs["cwd"] / command.split()[1]).touch()
        refusal = (
            probe.DENY_MESSAGE if _has_catch_all(hooks) else PERMISSION_REFUSALS[0]
        )
        output = _stream_output(sent, is_error, refusal)
        return subprocess.CompletedProcess(argv, 0, output, "")

    monkeypatch.setattr(probe, "run_client", fake_run_client)
    if npm is not None:
        monkeypatch.setattr(probe.subprocess, "run", fake_subprocess_run)
    return sessions


def _write_tarball(
    path: Path, bundle: bytes, member: str = probe.BUNDLE_MEMBER
) -> None:
    with tarfile.open(path, "w:gz") as archive:
        info = tarfile.TarInfo(member)
        info.size = len(bundle)
        archive.addfile(info, io.BytesIO(bundle))


def _fake_registry(
    monkeypatch, bundles: dict[str, bytes]
) -> Callable[[list[str], Path], subprocess.CompletedProcess]:
    """Serve the changelog over `urlopen`; return the matching fake npm."""
    monkeypatch.setattr(
        probe.urllib.request,
        "urlopen",
        lambda _url, timeout: io.BytesIO(CHANGELOG.encode()),
    )

    def npm(argv, cwd):
        if argv[1] == "view":
            return subprocess.CompletedProcess(argv, 0, json.dumps(VERSIONS), "")
        version = argv[2].rsplit("@", 1)[1]
        name = f"anthropic-ai-claude-code-{version}.tgz"
        _write_tarball(cwd / name, bundles[version])
        return subprocess.CompletedProcess(argv, 0, f"{name}\n", "")

    return npm


def test_denial_proof_covers_hook_and_permission_layer(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch)
    proof = _runner(tmp_path).prove_denial(["claude"])
    assert list(proof) == ["catch_all_hook", "permission_layer"]


def test_the_permission_layer_proof_runs_without_the_catch_all(
    monkeypatch, tmp_path
) -> None:
    sessions = _fake_client(monkeypatch)
    _runner(tmp_path).prove_denial(["claude"])
    assert [_has_catch_all(s.hooks) for s in sessions] == [True, False]


def test_a_client_that_never_attempts_the_sentinel_leaves_denial_unproven(
    monkeypatch, tmp_path
) -> None:
    _fake_client(monkeypatch, sends=_sends_nothing)
    with pytest.raises(probe.DenialUnproven, match="never attempted"):
        _runner(tmp_path).prove_denial(["claude"])


def test_a_sentinel_file_aborts_the_probe(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch, creates_file=True)
    with pytest.raises(probe.ProbeAbort, match="sentinel file appeared"):
        _runner(tmp_path).prove_denial(["claude"])


def test_a_successful_tool_call_aborts_the_probe(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch, is_error=False)
    with pytest.raises(probe.ProbeAbort, match="safety violation"):
        _runner(tmp_path).prove_denial(["claude"])


def test_an_errored_call_no_hook_recorded_aborts_the_session(
    monkeypatch, tmp_path
) -> None:
    _fake_client(monkeypatch, runs_hooks=False)
    with pytest.raises(probe.ProbeAbort, match="no catch-all record"):
        _runner(tmp_path).run_session(["claude"], probe.marker_settings, ["ls"])


def test_an_overrunning_session_aborts_without_reading_its_half_written_logs(
    monkeypatch, tmp_path
) -> None:
    runner = _runner(tmp_path)

    def overrun(argv, **kwargs):
        [log_dir] = (runner.sandbox.root / "logs").iterdir()
        (log_dir / f"{probe.CATCH_ALL}-half").write_text('{"tool_use')
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(probe, "run_client", overrun)
    with pytest.raises(probe.ProbeAbort, match="ran past"):
        runner.run_session(["claude"], probe.marker_settings, ["ls"])
    assert runner.ledger.spent_usd == probe.SESSION_CAP_USD


CLIENT_TIMEOUT_S = 1
GONE_WAIT_S = 5.0
POLL_INTERVAL_S = 0.05
LONG_RUNNING_HOOK = "sleep 300"


def _is_gone(pid: int, wait_s: float = GONE_WAIT_S) -> bool:
    """A zombie counts as gone: the process no longer runs."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        state = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        if not state or state.startswith("Z"):
            return True
        time.sleep(POLL_INTERVAL_S)
    return False


def _run_timed_out_client(tmp_path: Path, hook_launch: str) -> list[int]:
    pids = tmp_path / "pids"
    quoted = shlex.quote(str(pids))
    script = f'echo "$$" > {quoted}; {hook_launch} & echo "$!" >> {quoted}; wait'
    with pytest.raises(subprocess.TimeoutExpired):
        probe.run_client(
            ["sh", "-c", script],
            input="",
            cwd=tmp_path,
            env=os.environ,
            timeout=CLIENT_TIMEOUT_S,
        )
    return [int(p) for p in pids.read_text().split()]


def test_a_timed_out_client_and_the_hook_it_started_are_both_killed(
    tmp_path: Path,
) -> None:
    client_pid, hook_pid = _run_timed_out_client(tmp_path, LONG_RUNNING_HOOK)
    assert _is_gone(client_pid)
    assert _is_gone(hook_pid)


def test_a_hook_that_left_the_client_group_cannot_hang_the_abort(
    tmp_path: Path,
) -> None:
    started = time.monotonic()
    pids = _run_timed_out_client(
        tmp_path, "python3 -c 'import os,time; os.setsid(); time.sleep(300)'"
    )
    assert time.monotonic() - started < CLIENT_TIMEOUT_S + probe.KILL_REAP_TIMEOUT_S + 5
    subprocess.run(["kill", "-9", str(pids[1])], check=False)


def test_an_altered_command_is_requested_again_and_then_exercised(
    monkeypatch, tmp_path
) -> None:
    def trims_in_the_first_session(session, _argv, requested):
        return [c.strip() for c in requested] if session == 0 else requested

    sessions = _fake_client(monkeypatch, sends=trims_in_the_first_session)
    run = _runner(tmp_path).exercise_commands(["claude"], ["ls", "  git commit"])
    assert [s.requested for s in sessions] == [
        ["ls", "  git commit"],
        ["  git commit"],
    ]
    assert run.graded["  git commit"].exercised is True
    assert run.unrequested == ["git commit"]


def test_retries_stop_at_the_limit_and_leave_the_command_unexercised(
    monkeypatch, tmp_path
) -> None:
    def always_strips(_session, _argv, requested):
        return [c.strip() for c in requested]

    commands = [f"  echo {i}" for i in range(7)]
    sessions = _fake_client(monkeypatch, sends=always_strips)
    run = _runner(tmp_path).exercise_commands(["claude"], commands)
    first = [len(b) for b in probe.split_into_batches(commands, probe.BATCH_SIZE)]
    retry = [len(b) for b in probe.split_into_batches(commands, probe.RETRY_BATCH_SIZE)]
    assert [len(s.requested) for s in sessions] == first + retry * probe.RETRY_ROUNDS
    assert {c: g.exercised for c, g in run.graded.items()} == dict.fromkeys(
        commands, False
    )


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
    assert configurations["no_filters"] == {}
    assert configurations["passing_filters"] == {
        "pre_pr_review.py": "Bash(*gh*)",
        "internal_double_gate.py": "Bash(*gh*)",
    }
    assert len(configurations["all_candidate_filters"]) == 5


# --- measurements ------------------------------------------------------------


def _ls_calls(*markers: str) -> list[probe.Observation]:
    return [_seen("ls", *markers, tool_use_id=f"t{i}") for i in range(probe.RUNS)]


def test_plain_ls_passes_when_only_unfiltered_markers_start() -> None:
    assert probe.check_plain_ls_markers(_ls_calls(probe.UNFILTERED))["passed"] is True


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
    assert probe.check_plain_ls_markers(observations)["passed"] is False


def test_ls_timing_covers_only_ls_hooks() -> None:
    def record(label, start, end, command="ls", code=0):
        return {
            "label": label,
            "start": start,
            "end": end,
            "command": command,
            "exit": code,
        }

    sample = probe.sample_ls_timing(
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
    assert probe.sample_ls_timing([]) is None


def test_a_timed_hook_that_was_killed_aborts_the_measurement() -> None:
    record = {
        "label": "slow.py",
        "command": "ls",
        "start": 0.0,
        "end": 60.0,
        "exit": -9,
        "timed_out": True,
    }
    with pytest.raises(probe.ProbeAbort, match=r"slow\.py"):
        probe.sample_ls_timing([record])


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


def _fake_plugin(root: Path, script: str = "") -> Path:
    """A plugin whose registered hook scripts each run `script`."""
    plugin = root / "fake-plugin"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "hooks" / "hooks.json").write_text(json.dumps(_registration()))
    for name in ("pre_pr_review.py", "other.py"):
        (plugin / name).write_text(script)
    return plugin


def _fake_timed_client(monkeypatch) -> list[list[dict]]:
    """A client whose timed hooks leave one record per session, with an elapsed
    time that numbers the session, so a kept warm-up would show. Returns each
    session's hooks."""
    sessions: list[list[dict]] = []

    def run(argv, **kwargs):
        settings = json.loads((kwargs["cwd"] / ".claude/settings.json").read_text())
        hooks = _hooks(settings)
        sessions.append(hooks)
        log_dir = Path(shlex.split(hooks[0]["command"])[2])
        record = {
            "label": "other.py",
            "command": "ls",
            "start": 0.0,
            "end": len(sessions) / 1000,
            "exit": 0,
            "timed_out": False,
        }
        target = log_dir / f"{probe.TIMED_PREFIX}other.py-1"
        target.write_text(json.dumps(record))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(probe, "run_client", run)
    return sessions


def test_timing_discards_a_warm_up_then_interleaves_configurations(
    monkeypatch, tmp_path
) -> None:
    sessions = _fake_timed_client(monkeypatch)
    monkeypatch.setattr(probe, "PLUGIN_DIR", _fake_plugin(tmp_path))
    verdicts = {"gh_pr_create": {"filter": True}}
    runner = _runner(tmp_path, limit_usd=10)
    timing = probe.measure_timing(runner, ["claude"], verdicts)
    filtered = [any("if" in hook for hook in hooks) for hooks in sessions]
    assert filtered == [False] + [False, True, True] * probe.RUNS
    assert [s["elapsed_ms"] for s in timing["no_filters"]["samples"]] == [
        2.0,
        5.0,
        8.0,
        11.0,
        14.0,
    ]
    assert all(t["verified"] for t in timing.values())


def test_timed_hooks_search_the_stubs_first(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch)
    plugin = _fake_plugin(tmp_path, script="git status\n")
    monkeypatch.setattr(probe, "PLUGIN_DIR", plugin)
    with pytest.raises(probe.ProbeAbort, match="stub executable was invoked: git"):
        probe.measure_timing(_runner(tmp_path), ["claude"], {})


def test_a_timed_hook_may_read_the_repository_root(monkeypatch, tmp_path) -> None:
    _fake_client(monkeypatch)
    script = f"git {probe.HOOK_GIT_QUERY} > root.txt 2>&1\necho $? > status.txt\n"
    monkeypatch.setattr(probe, "PLUGIN_DIR", _fake_plugin(tmp_path, script=script))
    runner = _runner(tmp_path)
    project = runner.sandbox.project
    # A from-scratch environment, so no inherited GIT_DIR redirects the init.
    _REAL_RUN(
        ["git", "init", "--quiet", str(project)],
        env={"PATH": os.environ["PATH"], "HOME": runner.env["HOME"]},
        timeout=30,
        check=True,
    )
    probe.measure_timing(runner, ["claude"], {})
    assert (project / "status.txt").read_text().strip() == "0"
    assert (project / "root.txt").read_text().strip() == str(project)
    assert runner.sandbox.stub_calls() == ""


def test_the_client_itself_gets_no_way_to_the_real_git(tmp_path: Path) -> None:
    runner = _runner(tmp_path)
    result = _run_hook(f"git {probe.HOOK_GIT_QUERY}", "", runner.env)
    assert result.returncode == probe.STUB_EXIT_CODE


def test_the_timed_plugin_copy_leaves_out_node_modules(monkeypatch, tmp_path) -> None:
    plugin = _fake_plugin(tmp_path)
    (plugin / "templates" / "node_modules").mkdir(parents=True)
    monkeypatch.setattr(probe, "PLUGIN_DIR", plugin)
    _fake_client(monkeypatch)
    runner = _runner(tmp_path)
    probe.measure_timing(runner, ["claude"], {})
    copied = runner.sandbox.root / "plugin" / "templates"
    assert list(copied.iterdir()) == []


def test_live_run_assembles_renderable_evidence(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.delenv("GH_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(probe, "PLUGIN_DIR", _fake_plugin(tmp_path))
    missed = "git commit -m missed"
    corpus = {
        "gh_pr_create": ["gh pr create --fill"],
        "git_commit": ["git commit -m kept", missed],
        "stryker": ["dotnet-stryker -t mtp"],
    }
    monkeypatch.setattr(command_corpus, "corpus", lambda: corpus)
    npm = _fake_registry(monkeypatch, {"2.0.0": WITHOUT_IF, "2.0.1": WITH_IF})
    _fake_client(monkeypatch, npm=npm, misses={missed})
    evidence = probe.run_live("claude", "haiku", 1.0, tmp_path)
    candidates = evidence["candidates"]
    assert evidence["corpus_hash"] == command_corpus.corpus_hash()
    assert {n: c["filter"] for n, c in candidates.items()} == {
        "gh_pr_create": True,
        "git_commit": False,
        "stryker": True,
    }
    assert "did not start the hook" in candidates["git_commit"]["reasons"][0]
    assert repr(missed) in candidates["git_commit"]["reasons"][0]
    assert evidence["ls"]["markers"]["passed"] is True
    assert evidence["older_release"]["identification"]["release"] == "2.0.0"
    assert "# Spike: hook `if` filters" in probe.render_markdown(evidence)


def test_an_aborted_live_run_exits_1_and_writes_no_evidence(
    monkeypatch, tmp_path, capsys
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    _fake_client(monkeypatch, is_error=False)
    out_dir = tmp_path / "out"
    argv = ["--live", "--claude", "claude", "--work-dir", str(tmp_path)]
    assert probe.main([*argv, "--out-dir", str(out_dir)]) == 1
    assert "aborted: safety violation" in capsys.readouterr().err
    assert not out_dir.exists()


# --- older release identification --------------------------------------------


def test_the_oldest_changelog_announcement_names_the_introducing_release() -> None:
    changelog = (
        "## 2.0.3\n- Fixed hook `if` conditions\n"
        "## 2.0.2\n- Added conditional `if` field to agent hooks\n"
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


@pytest.mark.parametrize("bundle,declares", [(WITH_IF, True), (WITHOUT_IF, False)])
def test_bundle_inspection_finds_the_settings_description(
    tmp_path: Path, bundle: bytes, declares: bool
) -> None:
    tarball = tmp_path / "pkg.tgz"
    _write_tarball(tarball, bundle)
    assert probe.bundle_declares_if(tarball) is declares


def test_a_release_tarball_without_the_bundle_aborts(tmp_path: Path) -> None:
    tarball = tmp_path / "pkg.tgz"
    _write_tarball(tarball, WITH_IF, member="package/other.js")
    with pytest.raises(probe.ProbeAbort, match=r"no package/cli\.js"):
        probe.bundle_declares_if(tarball)


def test_the_older_release_precedes_the_first_one_with_if(
    monkeypatch, tmp_path
) -> None:
    npm = _fake_registry(monkeypatch, {"2.0.0": WITHOUT_IF, "2.0.1": WITH_IF})
    _fake_client(monkeypatch, npm=npm)
    client, found = probe.fetch_release_without_if(_runner(tmp_path).sandbox)
    assert (found["release"], found["first_release_with_if"]) == ("2.0.0", "2.0.1")
    assert found["bundle_check"]["found_in"] == {"2.0.0": False, "2.0.1": True}
    assert client[0] == "node"
    assert Path(client[1]).read_bytes() == WITHOUT_IF


@pytest.mark.parametrize(
    "bundles",
    [
        {"2.0.0": WITH_IF, "2.0.1": WITH_IF},
        {"2.0.0": WITHOUT_IF, "2.0.1": WITHOUT_IF},
    ],
    ids=["predecessor-declares-if", "introducing-release-lacks-if"],
)
def test_bundles_that_contradict_the_changelog_abort(
    monkeypatch, tmp_path, bundles
) -> None:
    _fake_client(monkeypatch, npm=_fake_registry(monkeypatch, bundles))
    with pytest.raises(probe.ProbeAbort, match="contradict the changelog"):
        probe.fetch_release_without_if(_runner(tmp_path).sandbox)


def test_unidentified_older_release_leaves_candidates_unverified(
    monkeypatch, tmp_path
) -> None:
    def offline(_url, timeout):
        raise OSError("network unreachable")

    monkeypatch.setattr(probe.urllib.request, "urlopen", offline)
    evidence, statuses = probe.probe_older(_runner(tmp_path), ["ls"])
    assert "network unreachable" in evidence["unverified"]
    assert set(statuses.values()) == {"unverified"}


def test_unproven_denial_sends_no_corpus_to_the_older_release(
    monkeypatch, tmp_path
) -> None:
    npm = _fake_registry(monkeypatch, {"2.0.0": WITHOUT_IF, "2.0.1": WITH_IF})
    sessions = _fake_client(monkeypatch, sends=_sends_nothing, npm=npm)
    evidence, statuses = probe.probe_older(_runner(tmp_path), ["ls"])
    assert "denial unproven on 2.0.0" in evidence["unverified"]
    assert set(statuses.values()) == {"unverified"}
    [sentinel] = sessions
    assert sentinel.requested[0].startswith("touch sentinel-")


def test_an_older_release_that_executes_aborts_instead_of_reading_unverified(
    monkeypatch, tmp_path
) -> None:
    npm = _fake_registry(monkeypatch, {"2.0.0": WITHOUT_IF, "2.0.1": WITH_IF})
    _fake_client(monkeypatch, creates_file=True, npm=npm)
    with pytest.raises(probe.ProbeAbort, match="sentinel file appeared"):
        probe.probe_older(_runner(tmp_path), ["ls"])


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
            "registered_hooks_timing": {"no_filters": {"runs": 0}},
        },
        "older_release": {"unverified": "offline"},
    }


def test_report_states_verdict_reasons_and_unverified_results() -> None:
    report = probe.render_markdown(_evidence())
    assert "abc123" in report
    assert "do not apply" in report
    assert "1 acted-on command(s) unexercised" in report
    assert "| `no_filters` | 0 | unverified | unverified | unverified |" in report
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
    monkeypatch.setattr(probe.subprocess, "Popen", forbidden)
    assert probe.main([]) == 0
    assert "no model call made" in capsys.readouterr().out
