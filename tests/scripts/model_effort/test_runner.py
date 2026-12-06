"""Trial runner: a fixture is staged into a fresh temp dir per trial and the CLI is invoked with an isolating argv.
A stub executable stands in for `claude` and records its argv, cwd and the files it saw.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import ClassVar

import pytest
from ab_constants import TIMEOUT_SECONDS
from ab_inputs import make_directory_fixture, make_file_fixture, read_tree, trial_config
from ab_signals import (
    INTERRUPT_SIGNALS,
    blocked_signals,
    raise_keyboard_interrupt,
    signal_own_thread,
)
from ab_stub_claude import StubClaude, flag_value
from model_effort import invocation, runner
from model_effort.fixtures import staged_name

# Timing bounds are derived from these, not fixed seconds, so a machine loaded by
# `pytest -n auto` does not fail them.
#
# How long a stub, or its pipe holder, runs when a test needs it to outlast the trial.
STUB_RUN_SECONDS = 30
# Deadline for a trial the test expects to time out: long enough for the stub to
# start on a loaded machine, and still well short of STUB_RUN_SECONDS.
TRIAL_DEADLINE_SECONDS = TIMEOUT_SECONDS * 3
# Deadline for a trial the test expects to finish on its own.
LONG_TRIAL_DEADLINE_SECONDS = STUB_RUN_SECONDS
# A run that returns within this did not wait for a holder sleeping STUB_RUN_SECONDS.
MAX_ELAPSED_WITHOUT_WAITING_SECONDS = STUB_RUN_SECONDS / 2
# How long after the trial deadline a surviving grandchild writes its marker.
GRANDCHILD_MARGIN_SECONDS = 4
# Short grace for the output of an exited child, so the tests do not wait the real 5 s.
HOLDER_GRACE_SECONDS = 1


class TestStagingFixtures:
    def test_file_fixture_is_staged_under_an_opaque_name_that_keeps_its_extension(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir)
        fixture = make_file_fixture(fixture_root)

        runner.run_trial(fixture, trial_config(stub))

        assert stub.calls[0]["files_before"] == {staged_name(fixture): "<form></form>"}
        assert staged_name(fixture).endswith(".html")

    @pytest.mark.parametrize("kind", ["directory", "file"])
    @pytest.mark.parametrize(
        "stem", ["clean-pagination", "all-criteria-met", "scope-drift-fake-red"]
    )
    def test_neither_staged_path_nor_prompt_contains_a_verdict_revealing_stem(
        self, stub_dir, fixture_root, stem, kind
    ):
        stub = StubClaude(stub_dir)
        if kind == "directory":
            fixture = fixture_root / stem
            (fixture / "src").mkdir(parents=True)
            (fixture / "src" / "app.py").write_text("x", encoding="utf-8")
        else:
            fixture = make_file_fixture(fixture_root, f"{stem}.md", "x")

        runner.run_trial(fixture, trial_config(stub))

        call = stub.calls[0]
        assert stem not in "".join(call["files_before"]), f"{kind} staged path leaks"
        assert stem not in flag_value(call["argv"], "-p"), f"{kind} prompt leaks"
        assert stem not in call["cwd"], f"{kind} cwd leaks"

    def test_directory_fixture_is_staged_with_nested_files(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir)
        fixture = make_directory_fixture(fixture_root)

        runner.run_trial(fixture, trial_config(stub))

        staged = staged_name(fixture)
        assert stub.calls[0]["files_before"] == {
            f"{staged}/README.md": "readme",
            f"{staged}/src/app.py": "print('app')",
            f"{staged}/src/deep/util.py": "print('util')",
        }

    @pytest.mark.parametrize(
        "make_fixture",
        [make_file_fixture, make_directory_fixture],
        ids=["file", "directory"],
    )
    def test_two_trials_each_see_a_pristine_copy_and_source_is_unchanged(
        self, make_fixture, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir, tamper=True)
        fixture = make_fixture(fixture_root)
        source_before = read_tree(fixture)

        runner.run_trial(fixture, trial_config(stub))
        runner.run_trial(fixture, trial_config(stub))

        first, second = stub.calls
        assert first["files_before"] == second["files_before"]
        assert not any("TAMPERED" in text for text in second["files_before"].values())
        assert read_tree(fixture) == source_before

    def test_trials_run_in_distinct_temp_dirs(self, stub_dir, fixture_root):
        stub = StubClaude(stub_dir)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(stub))
        runner.run_trial(fixture, trial_config(stub))

        assert stub.calls[0]["cwd"] != stub.calls[1]["cwd"]

    def test_temp_dir_is_removed_after_the_trial(self, stub_dir, fixture_root):
        stub = StubClaude(stub_dir)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(stub))

        assert not Path(stub.calls[0]["cwd"]).exists()

    @pytest.mark.slow
    def test_temp_dir_is_removed_after_a_timeout(self, stub_dir, fixture_root):
        stub = StubClaude(stub_dir, sleep=STUB_RUN_SECONDS)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(
            fixture, trial_config(stub), trial_timeout_seconds=TRIAL_DEADLINE_SECONDS
        )

        assert stub.calls, "the stub never started, so the timeout proved nothing"
        assert not Path(stub.calls[0]["cwd"]).exists()

    def test_symlinks_in_a_directory_fixture_are_copied_as_links(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir)
        fixture = make_directory_fixture(fixture_root)
        outside = make_file_fixture(fixture_root, "outside.txt", "outside")
        (fixture / "link.txt").symlink_to(outside)

        runner.run_trial(fixture, trial_config(stub))

        assert stub.calls[0]["symlinks"] == [f"{staged_name(fixture)}/link.txt"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
    def test_temp_dir_that_cannot_be_removed_is_reported_on_stderr(
        self, stub_dir, fixture_root, capsys
    ):
        stub = StubClaude(stub_dir, lock_subdir=True)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(stub))

        leftover = Path(stub.calls[0]["cwd"])
        try:
            assert "could not remove" in capsys.readouterr().err
        finally:
            (leftover / "locked").chmod(0o700)
            shutil.rmtree(leftover)


class TestSignalsAroundSpawn:
    def test_interrupt_signals_are_blocked_while_the_process_starts_and_free_afterwards(
        self, stub_dir, fixture_root, monkeypatch
    ):
        blocked_during_spawn = []
        real_popen = subprocess.Popen

        def record_mask_then_spawn(*args, **kwargs):
            blocked_during_spawn.append(blocked_signals())
            return real_popen(*args, **kwargs)

        monkeypatch.setattr(subprocess, "Popen", record_mask_then_spawn)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(StubClaude(stub_dir)))

        assert set(INTERRUPT_SIGNALS) <= blocked_during_spawn[0]
        assert not set(INTERRUPT_SIGNALS) & blocked_signals()

    def test_the_cli_process_gets_no_stdin_and_its_own_session(
        self, stub_dir, fixture_root, monkeypatch
    ):
        spawn_options = []
        real_popen = subprocess.Popen

        def record_options_then_spawn(*args, **kwargs):
            spawn_options.append(kwargs)
            return real_popen(*args, **kwargs)

        monkeypatch.setattr(subprocess, "Popen", record_options_then_spawn)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(StubClaude(stub_dir)))

        assert spawn_options[0]["stdin"] == subprocess.DEVNULL
        assert spawn_options[0]["start_new_session"] is True

    def test_signals_are_free_again_when_the_binary_cannot_start(self, fixture_root):
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(fixture, trial_config(claude_bin="/no/such/claude"))

        assert record.exit_code == runner.COMMAND_NOT_RUNNABLE_EXIT_CODE
        assert not set(INTERRUPT_SIGNALS) & blocked_signals()

    def test_the_cli_process_starts_with_the_interrupt_signals_unblocked(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(stub))

        blocked_in_child = set(stub.calls[0]["blocked_signals"])
        assert not {signum.name for signum in INTERRUPT_SIGNALS} & blocked_in_child

    def test_signal_arriving_during_the_spawn_still_kills_the_new_process_group(
        self, stub_dir, fixture_root, monkeypatch
    ):
        stub = StubClaude(stub_dir, sleep=STUB_RUN_SECONDS)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")
        children = []
        real_popen = subprocess.Popen

        def spawn_then_terminate(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            children.append(child)
            signal_own_thread(signal.SIGTERM)
            return child

        monkeypatch.setattr(subprocess, "Popen", spawn_then_terminate)
        previous = signal.signal(signal.SIGTERM, raise_keyboard_interrupt)
        try:
            with pytest.raises(KeyboardInterrupt):
                runner.run_trial(fixture, trial_config(stub))
            assert children[0].poll() is not None, "the child outlived the interrupt"
        finally:
            signal.signal(signal.SIGTERM, previous)
            for child in children:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def test_interrupt_signals_are_blocked_while_the_group_is_killed_and_free_afterwards(
        self, stub_dir, fixture_root, monkeypatch
    ):
        stub = StubClaude(stub_dir, sleep=STUB_RUN_SECONDS)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")
        blocked_during_kill = []
        # Call-through spy on `_kill_process_group`: it records the signal mask at
        # the kill. The mask is not visible from outside the process.
        real_kill = runner._kill_process_group
        real_popen = subprocess.Popen

        def record_mask_then_kill(process):
            blocked_during_kill.append(blocked_signals())
            real_kill(process)

        def spawn_then_terminate(*args, **kwargs):
            child = real_popen(*args, **kwargs)
            signal_own_thread(signal.SIGTERM)
            return child

        monkeypatch.setattr(runner, "_kill_process_group", record_mask_then_kill)
        monkeypatch.setattr(subprocess, "Popen", spawn_then_terminate)
        previous = signal.signal(signal.SIGTERM, raise_keyboard_interrupt)
        try:
            with pytest.raises(KeyboardInterrupt):
                runner.run_trial(fixture, trial_config(stub))
        finally:
            signal.signal(signal.SIGTERM, previous)

        assert blocked_during_kill, "the process group was never killed"
        assert set(INTERRUPT_SIGNALS) <= blocked_during_kill[0]
        assert not set(INTERRUPT_SIGNALS) & blocked_signals()


class TestTrialEnvironment:
    PARENT: ClassVar[dict[str, str]] = {
        "CLAUDE_CODE_SESSION_ID": "parent-session",
        "CLAUDE_CODE_ENTRYPOINT": "cli",
        "HOME": "/home/me",
        "PATH": "/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C",
        "AWS_SECRET_ACCESS_KEY": "secret",
        "GITHUB_TOKEN": "token",
        "ANTHROPIC_API_KEY": "key",
        "CLAUDE_CODE_OAUTH_TOKEN": "oauth",
    }

    def test_the_env_is_built_from_the_allowlist_plus_the_one_credential_the_cli_uses(
        self,
    ):
        env = invocation.build_trial_env(self.PARENT)

        assert env == {
            "HOME": "/home/me",
            "PATH": "/bin",
            "LANG": "C.UTF-8",
            "LC_ALL": "C",
            "ANTHROPIC_API_KEY": "key",
        }

    def test_with_a_credential_variable_home_is_the_empty_temp_home(self, tmp_path):
        env = invocation.build_trial_env(self.PARENT, tmp_path)

        assert env["HOME"] == str(tmp_path)

    def test_without_a_credential_variable_home_is_kept_for_the_keychain_login(
        self, tmp_path
    ):
        parent = {"HOME": "/home/me", "PATH": "/bin"}

        assert invocation.build_trial_env(parent, tmp_path) == parent

    def test_test_commands_get_no_credential_and_a_temp_home(self, tmp_path):
        env = invocation.build_check_env(self.PARENT, tmp_path)

        assert env == {
            "HOME": str(tmp_path),
            "PATH": "/bin",
            "LANG": "C.UTF-8",
            "LC_ALL": "C",
        }

    def test_the_cli_process_receives_only_allowlisted_variables(
        self, stub_dir, fixture_root, monkeypatch
    ):
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "parent-session")
        monkeypatch.setenv("DROP_ME", "1")
        stub = StubClaude(stub_dir)

        runner.run_trial(make_file_fixture(fixture_root), trial_config(stub))

        env_names = stub.calls[0]["env_names"]
        assert "CLAUDE_CODE_SESSION_ID" not in env_names
        assert "DROP_ME" not in env_names
        assert "PATH" in env_names and "HOME" in env_names


def _wait_until_marker_due(spawned: Path, delay: float) -> None:
    """Sleep until a grandchild that survived would have written its marker.

    The grandchild touches `spawned` as it starts its `delay`, so the wait counts
    from the grandchild's own start: a slow start cannot end the wait early.
    """
    margin = 1.5
    remaining = spawned.stat().st_mtime + delay + margin - time.time()
    if remaining > 0:
        time.sleep(remaining)


def _process_gone_within(pid: int, seconds: float) -> bool:
    """True once `pid` no longer exists; a killed orphan is reaped a moment after the kill."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)


@pytest.fixture
def short_output_grace(monkeypatch) -> None:
    monkeypatch.setattr(runner, "KILL_COLLECT_TIMEOUT_SECONDS", HOLDER_GRACE_SECONDS)


class TestExecution:
    def test_exit_code_stdout_and_stderr_are_captured_for_a_failing_run(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(
            stub_dir, exit_code=3, stdout="out-line", stderr="boom: bad model"
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(fixture, trial_config(stub))

        assert (record.exit_code, record.stdout, record.stderr, record.timed_out) == (
            3,
            "out-line",
            "boom: bad model",
            False,
        )

    def test_successful_run_reports_zero_exit_and_not_timed_out(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir, stdout="ok")
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(fixture, trial_config(stub))

        assert (record.exit_code, record.stdout, record.timed_out) == (0, "ok", False)

    def test_output_that_is_not_utf8_is_decoded_with_replacement_characters(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir, stdout_hex="6f6bff")
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(fixture, trial_config(stub))

        assert (record.exit_code, record.stdout) == (0, "ok�")

    @pytest.mark.slow
    def test_run_exceeding_the_time_limit_is_marked_timed_out(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(stub_dir, sleep=STUB_RUN_SECONDS)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture, trial_config(stub), trial_timeout_seconds=TRIAL_DEADLINE_SECONDS
        )

        assert stub.calls, "the stub never started, so the timeout proved nothing"
        assert record.timed_out is True
        assert record.exit_code is None

    def test_clean_exit_is_not_a_timeout_when_a_descendant_holds_the_pipes_open(
        self, stub_dir, fixture_root, short_output_grace
    ):
        stub = StubClaude(
            stub_dir, stdout="result", exit_code=0, holder_sleep=STUB_RUN_SECONDS
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture,
            trial_config(stub),
            trial_timeout_seconds=LONG_TRIAL_DEADLINE_SECONDS,
        )

        # Well short of the holder's sleep: the run did not wait for it.
        assert (
            time.time() - stub.calls[0]["started_at"]
            < MAX_ELAPSED_WITHOUT_WAITING_SECONDS
        )
        assert (record.exit_code, record.stdout, record.timed_out) == (
            0,
            "result",
            False,
        )

    def test_a_descendant_in_the_trials_group_is_killed_when_the_output_wait_ends(
        self, stub_dir, fixture_root, short_output_grace
    ):
        pid_file = stub_dir / "holder.pid"
        stub = StubClaude(
            stub_dir,
            stdout="result",
            holder_sleep=STUB_RUN_SECONDS,
            holder_pid_file=str(pid_file),
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture,
            trial_config(stub),
            trial_timeout_seconds=LONG_TRIAL_DEADLINE_SECONDS,
        )

        holder_pid = int(pid_file.read_text(encoding="utf-8"))
        assert (record.exit_code, record.timed_out) == (0, False)
        assert _process_gone_within(holder_pid, TRIAL_DEADLINE_SECONDS)

    @pytest.mark.slow
    def test_a_timed_out_trial_keeps_the_output_written_before_the_kill(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(
            stub_dir,
            sleep=STUB_RUN_SECONDS,
            early_stdout="partial stdout",
            early_stderr="partial stderr",
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture, trial_config(stub), trial_timeout_seconds=TRIAL_DEADLINE_SECONDS
        )

        assert record.timed_out is True
        assert (record.stdout, record.stderr) == ("partial stdout", "partial stderr")

    def test_failing_exit_code_is_kept_when_a_descendant_holds_the_pipes_open(
        self, stub_dir, fixture_root, short_output_grace
    ):
        stub = StubClaude(
            stub_dir, stderr="boom", exit_code=3, holder_sleep=STUB_RUN_SECONDS
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture,
            trial_config(stub),
            trial_timeout_seconds=LONG_TRIAL_DEADLINE_SECONDS,
        )

        assert (record.exit_code, record.stderr, record.timed_out) == (3, "boom", False)

    @pytest.mark.slow
    def test_output_is_kept_when_a_descendant_in_another_session_holds_the_pipes(
        self, stub_dir, fixture_root, short_output_grace
    ):
        pid_file = stub_dir / "holder.pid"
        stub = StubClaude(
            stub_dir,
            stdout="result",
            holder_sleep=STUB_RUN_SECONDS,
            holder_new_session=True,
            holder_pid_file=str(pid_file),
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        try:
            record = runner.run_trial(
                fixture,
                trial_config(stub),
                trial_timeout_seconds=LONG_TRIAL_DEADLINE_SECONDS,
            )
        finally:
            # Out of the trial's group, so the runner cannot kill it; the test does.
            if pid_file.exists():
                try:
                    os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)
                except ProcessLookupError:
                    pass

        # Well short of the holder's sleep: the run did not wait for it.
        assert (
            time.time() - stub.calls[0]["started_at"]
            < MAX_ELAPSED_WITHOUT_WAITING_SECONDS
        )
        assert (record.exit_code, record.stdout, record.timed_out) == (
            0,
            "result",
            False,
        )

    @pytest.mark.slow
    def test_child_that_outlives_the_deadline_is_still_a_timeout_with_a_descendant_holding_the_pipes(
        self, stub_dir, fixture_root
    ):
        stub = StubClaude(
            stub_dir, sleep=STUB_RUN_SECONDS, holder_sleep=STUB_RUN_SECONDS
        )
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        record = runner.run_trial(
            fixture, trial_config(stub), trial_timeout_seconds=TRIAL_DEADLINE_SECONDS
        )

        assert stub.calls, "the stub never started, so the timeout proved nothing"
        assert (record.exit_code, record.timed_out) == (None, True)

    def test_process_that_survives_the_kill_is_left_unreaped_after_a_bounded_wait(
        self, monkeypatch
    ):
        waits = []

        class UnkillableProcess:
            pid = 0

            def communicate(self, timeout):
                raise subprocess.TimeoutExpired("claude", timeout)

            def wait(self, timeout):
                waits.append(timeout)
                raise subprocess.TimeoutExpired("claude", timeout)

        monkeypatch.setattr(runner, "_kill_process_group", lambda _process: None)

        output = runner._kill_group_and_collect(UnkillableProcess())

        assert output == ("", "")
        assert waits == [runner.KILL_COLLECT_TIMEOUT_SECONDS]

    @pytest.mark.slow
    def test_timeout_kills_the_whole_process_group_not_just_the_child(
        self, stub_dir, fixture_root
    ):
        marker, spawned = stub_dir / "late.txt", stub_dir / "spawned.txt"
        # The grandchild writes its marker only after the deadline has passed.
        grandchild_delay = TRIAL_DEADLINE_SECONDS + GRANDCHILD_MARGIN_SECONDS
        stub = StubClaude(
            stub_dir,
            sleep=STUB_RUN_SECONDS,
            grandchild_marker=str(marker),
            grandchild_delay=grandchild_delay,
            grandchild_spawned=str(spawned),
        )

        runner.run_trial(
            make_file_fixture(fixture_root, "a.txt", "a"),
            trial_config(stub),
            trial_timeout_seconds=TRIAL_DEADLINE_SECONDS,
        )

        assert spawned.exists(), (
            "the grandchild never started, so the kill proved nothing"
        )
        _wait_until_marker_due(spawned, grandchild_delay)
        assert not marker.exists()

    @pytest.mark.slow
    def test_interrupt_kills_the_whole_process_group_before_propagating(
        self, stub_dir, fixture_root
    ):
        marker, spawned = stub_dir / "late.txt", stub_dir / "spawned.txt"
        # Time for the SIGINT and the group kill to land on a loaded machine.
        delay = TRIAL_DEADLINE_SECONDS
        stub = StubClaude(
            stub_dir,
            sleep=STUB_RUN_SECONDS,
            grandchild_marker=str(marker),
            grandchild_delay=delay,
            grandchild_spawned=str(spawned),
        )
        cancelled = threading.Event()

        def interrupt_once_spawned() -> None:
            deadline = time.monotonic() + TRIAL_DEADLINE_SECONDS
            while not spawned.exists() and time.monotonic() < deadline:
                if cancelled.wait(0.05):
                    return
            if spawned.exists() and not cancelled.is_set():
                signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)

        interrupter = threading.Thread(target=interrupt_once_spawned, daemon=True)
        interrupter.start()
        try:
            with pytest.raises(KeyboardInterrupt):
                runner.run_trial(
                    make_file_fixture(fixture_root, "a.txt", "a"),
                    trial_config(stub),
                    trial_timeout_seconds=60,
                )
        finally:
            cancelled.set()
            interrupter.join()

        assert spawned.exists()
        _wait_until_marker_due(spawned, delay)
        assert not marker.exists()

    def test_missing_claude_binary_yields_exit_127_with_the_os_error_as_stderr(
        self, tmp_path, fixture_root
    ):
        fixture = make_file_fixture(fixture_root, "a.txt", "a")
        missing = tmp_path / "no-such-claude"

        record = runner.run_trial(fixture, trial_config(claude_bin=str(missing)))

        assert (record.exit_code, record.timed_out) == (127, False)
        assert "no-such-claude" in record.stderr

    def test_non_executable_claude_binary_yields_exit_127(self, tmp_path, fixture_root):
        fixture = make_file_fixture(fixture_root, "a.txt", "a")
        not_executable = tmp_path / "claude-plain-file"
        not_executable.write_text("not a program", encoding="utf-8")
        not_executable.chmod(0o644)

        record = runner.run_trial(fixture, trial_config(claude_bin=str(not_executable)))

        assert record.exit_code == 127
        assert record.stderr != ""


class TestAfterTheCliExits:
    """Nothing the CLI started in its group survives it, and each trial has its own TMPDIR."""

    def test_a_grandchild_that_let_go_of_the_pipes_is_killed_when_the_cli_exits(
        self, stub_dir, fixture_root
    ):
        pid_file = stub_dir / "detached.pid"
        stub = StubClaude(
            stub_dir, detached_sleep=STUB_RUN_SECONDS, detached_pid_file=str(pid_file)
        )

        record = runner.run_trial(
            make_file_fixture(fixture_root, "a.txt", "a"),
            trial_config(stub),
            trial_timeout_seconds=LONG_TRIAL_DEADLINE_SECONDS,
        )

        assert record.exit_code == 0 and not record.timed_out
        assert _process_gone_within(int(pid_file.read_text()), TRIAL_DEADLINE_SECONDS)

    def test_the_group_is_killed_before_the_protected_paths_are_restored(
        self, stub_dir, fixture_root, monkeypatch
    ):
        events: list[str] = []
        real_kill = runner._kill_process_group
        monkeypatch.setattr(
            runner,
            "_kill_process_group",
            lambda process: (events.append("kill"), real_kill(process))[1],
        )
        monkeypatch.setattr(
            runner, "restore_protected_paths", lambda *_args: events.append("restore")
        )
        fixture = make_directory_fixture(fixture_root)
        config = dataclasses.replace(
            trial_config(StubClaude(stub_dir)), test_commands=("{python} -c pass",)
        )

        runner.run_trial(fixture, config)

        assert events[:2] == ["kill", "restore"]

    def test_each_trial_gets_its_own_tmpdir_outside_the_copy_removed_afterwards(
        self, stub_dir, fixture_root, monkeypatch
    ):
        monkeypatch.setenv("TMPDIR", str(stub_dir))
        stub = StubClaude(stub_dir)
        fixture = make_file_fixture(fixture_root, "a.txt", "a")

        runner.run_trial(fixture, trial_config(stub))
        runner.run_trial(fixture, trial_config(stub))

        first, second = (Path(call["tmpdir"]) for call in stub.calls)
        assert first != second
        assert first != stub_dir and second != stub_dir
        for call, tmpdir in zip(stub.calls, (first, second), strict=True):
            assert not tmpdir.is_relative_to(Path(call["cwd"]))
            assert not tmpdir.exists()
