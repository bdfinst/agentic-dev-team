"""The sync_base.py command line prints each result as JSON and exits zero."""

# ruff: noqa: F401, F811 (fixtures are imported from sync_base_helpers)

from __future__ import annotations

import json

import pytest
from sync_base_helpers import (
    behind_main,
    conflicting_edits,
    gh_stub,
    hermetic_git,
    repo,
    resolve,
    run_cli,
)


def test_cli_decide_skip_reason_prints_skip_and_changes_nothing(behind_main):
    repo = behind_main
    head, index = repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")
    done = run_cli(repo, "decide", "--skip-reason", "json")
    assert done.returncode == 0
    assert json.loads(done.stdout) == {
        "action": "skip",
        "reason": "json",
        "files": [],
        "guidance": "",
    }
    assert (repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")) == (head, index)


def test_cli_decide_on_a_clean_local_branch_behind_main_says_rebase(behind_main):
    done = run_cli(behind_main, "decide")
    assert done.returncode == 0
    assert json.loads(done.stdout)["action"] == "rebase"


def test_cli_decide_on_a_dirty_branch_lists_files_and_changes_nothing(behind_main):
    repo = behind_main
    (repo.path / "README.md").write_text("changed\n")
    repo.git("add", "README.md")
    head, index = repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")
    done = run_cli(repo, "decide")
    assert done.returncode == 0
    decision = json.loads(done.stdout)
    assert (decision["action"], decision["files"]) == ("stop-dirty", ["README.md"])
    assert (repo.git("rev-parse", "HEAD"), repo.git("ls-files", "-s")) == (head, index)


def test_cli_decide_since_a_non_default_ref_skips(behind_main):
    done = run_cli(behind_main, "decide", "--since", "abc1234")
    assert json.loads(done.stdout)["action"] == "skip"


def test_cli_decide_on_a_published_branch_says_merge(behind_main):
    behind_main.git("push", "-q", "-u", "origin", "feature/x")
    assert json.loads(run_cli(behind_main, "decide").stdout)["action"] == "merge"


def test_cli_start_prints_the_result_as_json(behind_main):
    repo = behind_main
    own = repo.commit("own.txt")
    done = run_cli(repo, "start")
    assert done.returncode == 0
    printed = json.loads(done.stdout)
    assert (printed["action"], printed["pre_sha"]) == ("rebased", own)
    assert printed["post_sha"] == repo.git("rev-parse", "HEAD")


def test_cli_start_passes_skip_reason_and_since_to_the_decision(behind_main):
    repo = behind_main
    head = repo.git("rev-parse", "HEAD")
    skipped = json.loads(run_cli(repo, "start", "--skip-reason", "json").stdout)
    assert (skipped["action"], skipped["reason"]) == ("skip", "json")
    other = json.loads(run_cli(repo, "start", "--since", "abc1234").stdout)
    assert other["action"] == "skip"
    assert repo.git("rev-parse", "HEAD") == head


@pytest.mark.parametrize(
    "args",
    [
        ("decide", "--skip-reason", "json"),
        ("start", "--skip-reason", "json"),
        ("start", "--since", "abc1234"),
        ("resolve-since", "--since", "main"),
    ],
    ids=["decide-skip", "start-skip", "start-other-since", "resolve-since"],
)
def test_cli_never_asks_gh_when_a_pull_request_cannot_change_the_answer(
    behind_main, gh_stub, args
):
    assert run_cli(behind_main, *args).returncode == 0
    assert not gh_stub.args_file.exists()


@pytest.mark.parametrize(
    ("command", "action"), [("decide", "merge"), ("start", "merged")]
)
def test_cli_asks_gh_before_rewriting_a_branch_with_an_open_pr(
    behind_main, gh_stub, command, action
):
    behind_main.commit("own.txt")
    gh_stub.answer("open")
    printed = json.loads(run_cli(behind_main, command).stdout)
    assert printed["action"] == action
    assert gh_stub.args_file.exists()


@pytest.mark.parametrize("command", ["continue", "finish", "abort"])
def test_cli_lifecycle_commands_with_nothing_to_do_print_json_and_exit_zero(
    repo, command
):
    done = run_cli(repo, command)
    assert done.returncode == 0
    assert json.loads(done.stdout)["action"] == f"nothing-to-{command}"


def test_cli_continue_then_finish_then_abort_walk_the_whole_update(repo):
    own = conflicting_edits(repo)
    assert json.loads(run_cli(repo, "start").stdout)["action"] == "conflict"
    resolve(repo)
    finished = json.loads(run_cli(repo, "continue").stdout)
    assert (finished["action"], finished["resolved_files"]) == ("rebased", ["f.txt"])
    aborted = json.loads(run_cli(repo, "abort").stdout)
    assert aborted["action"] == "aborted"
    assert repo.git("rev-parse", "HEAD") == own
    assert json.loads(run_cli(repo, "finish").stdout)["action"] == "nothing-to-finish"


@pytest.mark.parametrize(
    ("since", "resolved"),
    [
        ("main", "origin/main"),
        ("origin/main", "origin/main"),
        ("abc1234", "abc1234"),
        (None, None),
    ],
)
def test_cli_resolve_since_prints_the_ref_the_listing_must_diff_against(
    behind_main, since, resolved
):
    args = ["--since", since] if since else []
    done = run_cli(behind_main, "resolve-since", *args)
    assert done.returncode == 0
    assert json.loads(done.stdout) == {"since": resolved}
