"""Unit tests for hooks/boundary_events_write_guard.py.

The Write/Edit path match, the Bash write check (`bash_command_writes_to_ledger`)
and the `main()` dispatch for both.

In-process and stdin-monkeypatched, with the working directory set to a temp
directory so the real `emit_boundary_event` writes its rows there. The
real-subprocess end-to-end coverage lives in
`tests/hooks/test_boundary_events_write_guard.py` at the repo root.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN_DIR = _REPO_ROOT / "plugins" / "dev-team"
_TESTS_LIB = _PLUGIN_DIR / "tests" / "lib"

for _p in (_PLUGIN_DIR / "hooks", _TESTS_LIB):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import boundary_events_write_guard as guard
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

# Test-file-local constant (not `guard._LEDGER_NAME` — importing the code
# under test's own constant would make the test oracle circular).
_LEDGER_REL_PATH = ".claude/metrics/boundary-events.jsonl"


@pytest.fixture(autouse=True)
def _run_in_a_temp_directory(monkeypatch, tmp_path):
    """A guard call that falls back to cwd "." writes its block row under the
    temp directory, never under the repo."""
    monkeypatch.chdir(tmp_path)


def _ledger_rows(root):
    ledger = root / ".claude" / "metrics" / "boundary-events.jsonl"
    if not ledger.is_file():
        return []
    return [json.loads(line) for line in ledger.read_text().splitlines()]


# ---------------------------------------------------------------------------
# targets_ledger — path-form matrix (relative, absolute, "./"-prefixed)
# ---------------------------------------------------------------------------


def test_targets_ledger_relative_path(tmp_path):
    assert guard.targets_ledger(_LEDGER_REL_PATH, str(tmp_path))


def test_targets_ledger_dot_slash_prefixed_path(tmp_path):
    assert guard.targets_ledger("./" + _LEDGER_REL_PATH, str(tmp_path))


def test_targets_ledger_absolute_path(tmp_path):
    absolute = str(tmp_path / ".claude" / "metrics" / "boundary-events.jsonl")
    assert guard.targets_ledger(absolute, str(tmp_path))


def test_targets_ledger_false_for_unrelated_file_under_metrics(tmp_path):
    assert not guard.targets_ledger(
        ".claude/metrics/session-digest.jsonl", str(tmp_path)
    )


def test_targets_ledger_false_for_review_verdicts_store(tmp_path):
    """Slice 2's own store — matches the exact ledger name/path, not a
    `.claude/metrics/` prefix (plan Step 1.1 implementation note)."""
    assert not guard.targets_ledger(
        ".claude/metrics/review-verdicts.jsonl", str(tmp_path)
    )


def test_targets_ledger_false_for_empty_path(tmp_path):
    assert not guard.targets_ledger("", str(tmp_path))


def test_targets_ledger_true_for_relative_path_via_symlinked_cwd(tmp_path):
    """Review finding (Step 1.1 correction): `targets_ledger()` compared an
    `os.path.abspath`-normalized candidate against a
    `artifact_paths.resolve_file()`/git-resolved ledger path — an
    asymmetric comparison. `resolve_file()` -> `project_root()` finds the
    repo root via `git rev-parse --show-toplevel`, which resolves a
    symlinked `cwd` to its real location; joining `file_path` against the
    *unresolved* `cwd` then comparing only with `os.path.abspath` (no
    symlink resolution) left a genuine false negative whenever `cwd`
    itself is reached through a symlink. Reproduced here with a real git
    repo and a real symlink (not mocked — this is exactly the git/
    filesystem interaction that produced the asymmetry) to prove the fix:
    before the fix this returned False; after realpath'ing the `cwd`
    anchor, it correctly returns True."""
    real_repo = tmp_path / "real-repo"
    real_repo.mkdir()
    subprocess.run(
        ["git", "init", "-q"],
        cwd=str(real_repo),
        env=hermetic_git_env(home=tmp_path),
        check=True,
    )
    link_parent = tmp_path / "link-parent"
    link_parent.mkdir()
    symlinked_cwd = link_parent / "repo-link"
    os.symlink(str(real_repo), str(symlinked_cwd), target_is_directory=True)

    assert guard.targets_ledger(_LEDGER_REL_PATH, str(symlinked_cwd))


def test_targets_ledger_true_for_legacy_pre_migration_path(tmp_path):
    """Domain-review finding (#2171): `emit_boundary_event()` resolves the
    ledger with `resolve_file(..., migrate=True)` (the writer default),
    which `shutil.move`s an untracked `<project-root>/metrics/
    boundary-events.jsonl` into `.claude/metrics/boundary-events.jsonl`
    the next time anything emits, whenever the new-location file does not
    yet exist. Matching only the new location would let a Write/Edit plant
    a forged file at the legacy path — unguarded — that a later,
    legitimate emit then silently promotes into ledger history. Both
    locations must be blocked."""
    legacy = str(tmp_path / "metrics" / "boundary-events.jsonl")
    assert guard.targets_ledger(legacy, str(tmp_path))


def test_targets_ledger_false_for_legacy_unrelated_file(tmp_path):
    legacy_unrelated = str(tmp_path / "metrics" / "session-digest.jsonl")
    assert not guard.targets_ledger(legacy_unrelated, str(tmp_path))


# ---------------------------------------------------------------------------
# main() — in-process, stdin-monkeypatched (Write and Edit tool shapes)
# ---------------------------------------------------------------------------


def _stdin(monkeypatch, payload):
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))


def test_main_blocks_write_to_ledger(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Write",
            "tool_input": {"file_path": _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 2
    out = capsys.readouterr().out
    assert "emit_boundary_event()" in out
    assert "BLOCKED" in out


def test_main_blocks_edit_to_ledger(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Edit",
            "tool_input": {"file_path": _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 2
    out = capsys.readouterr().out
    assert "emit_boundary_event()" in out


def test_main_allows_write_to_unrelated_file(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Write",
            "tool_input": {"file_path": ".claude/metrics/session-digest.jsonl"},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_allows_write_to_review_verdicts_store(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Write",
            "tool_input": {"file_path": ".claude/metrics/review-verdicts.jsonl"},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_fails_open_on_missing_tool_input(monkeypatch, tmp_path, capsys):
    _stdin(monkeypatch, {"tool_name": "Write", "cwd": str(tmp_path)})
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_fails_open_on_non_json_stdin(monkeypatch, capsys):
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO("not-json"))
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_fails_open_on_empty_stdin(monkeypatch, capsys):
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_silent_pass_when_file_path_absent(monkeypatch, tmp_path, capsys):
    _stdin(monkeypatch, {"tool_name": "Write", "tool_input": {}, "cwd": str(tmp_path)})
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_fails_open_on_non_string_cwd_with_embedded_nul(monkeypatch, capsys):
    """`cwd` falls back to "." when it isn't a usable string — including a
    string containing an embedded NUL byte, which would otherwise reach
    `subprocess.run(cwd=...)` (inside `artifact_paths.project_root`, via
    `targets_ledger` -> `resolve_file`) and raise `ValueError`. This exact
    hazard was a previously-fixed real defect elsewhere in this codebase:
    #1904 item 16 in `artifact_paths.project_root`'s own docstring
    documents a `cwd` with an embedded NUL byte raising `ValueError` from
    `subprocess.run`, not `OSError` — escaping that function's "never
    raises" contract. `file_path` here names a file that is never the
    ledger regardless of what "." resolves to for the ambient test
    process, so this test stays deterministic across environments while
    still proving the NUL-byte `cwd` was normalized away before reaching
    any subprocess call (main() doesn't raise, and evaluation proceeds to
    an ordinary "not blocked" verdict rather than crashing)."""
    _stdin(
        monkeypatch,
        {
            "tool_name": "Write",
            "tool_input": {"file_path": ".claude/metrics/session-digest.jsonl"},
            "cwd": "bad\0cwd",
        },
    )
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_still_blocks_when_the_ledger_cannot_be_written(
    monkeypatch, tmp_path, capsys
):
    """A failing row write never changes the block: `.claude` is a regular file
    here, so the ledger directory cannot be created."""
    (tmp_path / ".claude").write_text("not a directory")
    _stdin(
        monkeypatch,
        {
            "tool_name": "Write",
            "tool_input": {"file_path": _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )

    assert guard.main() == 2
    out = capsys.readouterr().out
    assert "BLOCKED" in out
    assert "emit_boundary_event()" in out


def test_main_records_a_block_under_the_ledger_rule(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Edit",
            "tool_input": {"file_path": _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
            "session_id": "sess-1",
        },
    )

    assert guard.main() == 2
    capsys.readouterr()
    rows = _ledger_rows(tmp_path)
    assert [
        (r["hook"], r["tool"], r["decision"], r["matched_rule"], r["session_id"])
        for r in rows
    ] == [
        (
            "boundary_events_write_guard",
            "Edit",
            "block",
            "ledger-write-blocked",
            "sess-1",
        )
    ]


# ---------------------------------------------------------------------------
# bash_command_writes_to_ledger — write-shaped commands (Step 1.2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        # Redirect, across all four path forms (Examples Outline).
        "echo '{}' >> " + _LEDGER_REL_PATH,
        "echo '{}' >> /repo/" + _LEDGER_REL_PATH,
        "echo '{}' >> ./" + _LEDGER_REL_PATH,
        "cd .claude/metrics && echo '{}' >> boundary-events.jsonl",
        # Heredoc, caught via its trailing redirect operator, not `<<`.
        "cat <<'EOF' >> " + _LEDGER_REL_PATH + "\n{}\nEOF",
        # tee
        "echo '{}' | tee -a " + _LEDGER_REL_PATH,
        # tee with the ledger NOT as its first operand (review finding —
        # previously a false negative: the pattern required the ledger to
        # be tee's first argument).
        "tee /tmp/log " + _LEDGER_REL_PATH,
        # sed -i
        "sed -i 's/a/b/' " + _LEDGER_REL_PATH,
        # sed --in-place (GNU long form — review finding: previously only
        # `-i` matched).
        "sed --in-place 's/a/b/' " + _LEDGER_REL_PATH,
        # cp/mv/rm/truncate/dd
        "rm " + _LEDGER_REL_PATH,
        "mv " + _LEDGER_REL_PATH + " /tmp/moved.jsonl",
        "cp /tmp/copy.jsonl " + _LEDGER_REL_PATH,
        "truncate -s 0 " + _LEDGER_REL_PATH,
        "dd if=/dev/null of=" + _LEDGER_REL_PATH,
        # python3 -c with a write/append-mode open()
        "python3 -c \"open('" + _LEDGER_REL_PATH + "', 'w').write('{}')\"",
        "python3 -c \"open('" + _LEDGER_REL_PATH + "', 'a').write('{}')\"",
        # open() in read+write mode ("r+") — review finding: previously a
        # false negative, since only w/a/x-prefixed modes matched despite
        # "r+" permitting writes.
        "python3 -c \"open('" + _LEDGER_REL_PATH + "', 'r+').write('{}')\"",
        # open() with the keyword form of mode= — review finding:
        # previously a false negative, since the pattern only matched a
        # positional mode argument.
        "python3 -c \"open('" + _LEDGER_REL_PATH + "', mode='a').write('{}')\"",
        # `~/`-prefixed path — review finding: previously a false
        # negative, since the prefix character class excluded `~`.
        "echo '{}' >> ~/" + _LEDGER_REL_PATH,
        # Quoted path expanding an env var, with characters ($, {, })
        # previously excluded from the prefix character class (review
        # finding).
        "echo '{}' >> \"$CLAUDE_PROJECT_DIR/" + _LEDGER_REL_PATH + '"',
        # Quoted path containing a space in a directory component (review
        # finding: previously excluded from the prefix character class).
        "echo '{}' >> \"My Notes/" + _LEDGER_REL_PATH + '"',
        # Any program outside the read-only list is blocked, even for a read
        # (deny by default).
        "python3 -c \"print(open('" + _LEDGER_REL_PATH + "').read())\"",
        # Bypass forms: command substitution, an env-var prefix, a clobber
        # redirect, an extended in-place sed, an f-string open, ln.
        "echo '{}' >> \"$(git rev-parse --show-toplevel)/" + _LEDGER_REL_PATH + '"',
        "echo '{}' >> \"$CLAUDE_PROJECT_DIR\"/" + _LEDGER_REL_PATH,
        "echo '{}' >| " + _LEDGER_REL_PATH,
        "sed -Ei 's/a/b/' " + _LEDGER_REL_PATH,
        "ln -sf /tmp/x " + _LEDGER_REL_PATH,
        "ECHO '{}' >> " + _LEDGER_REL_PATH.upper(),
    ],
)
def test_bash_command_writes_to_ledger_true_for_write_shaped_commands(command):
    assert guard.bash_command_writes_to_ledger(command) is True


@pytest.mark.parametrize(
    "command",
    [
        "tail -20 " + _LEDGER_REL_PATH,
        "cat " + _LEDGER_REL_PATH,
        "grep foo " + _LEDGER_REL_PATH,
        "head " + _LEDGER_REL_PATH,
        # copying the ledger out reads it
        "cp " + _LEDGER_REL_PATH + " /tmp/copy.jsonl",
        # reads the ledger, writes elsewhere — tee's own target is not the ledger
        "cat " + _LEDGER_REL_PATH + " | tee /tmp/copy.jsonl",
        # write-shaped, but targets an unrelated file
        "echo '{}' >> .claude/metrics/session-digest.jsonl",
        "",
    ],
)
def test_bash_command_writes_to_ledger_false_for_read_or_unrelated_commands(command):
    assert guard.bash_command_writes_to_ledger(command) is False


def test_bash_command_writes_to_ledger_is_false_for_a_long_command_without_the_name():
    """A long command that never names the ledger is not parsed at all, so a
    padded `rm` ahead of an unrelated statement cannot stall the check."""
    long_command = "rm " + ("a" * 200_000) + " ; echo done"
    assert guard._LEDGER_NAME not in long_command

    assert guard.bash_command_writes_to_ledger(long_command) is False


def test_bash_command_writes_to_ledger_is_true_for_a_long_command_naming_it():
    long_command = "rm " + ("a" * 200_000) + " ; cat " + _LEDGER_REL_PATH

    assert guard.bash_command_writes_to_ledger(long_command) is True


# ---------------------------------------------------------------------------
# main() — Bash tool shape (Step 1.2)
# ---------------------------------------------------------------------------


def test_main_blocks_bash_redirect_to_ledger(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Bash",
            "tool_input": {"command": "echo '{}' >> " + _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 2
    out = capsys.readouterr().out
    assert "BLOCKED" in out
    assert "hooks/lib/boundary_events.py" in out
    assert "--event" in out
    assert "--subject-hash" in out
    # Bash-path message names the CLI, not the Python-only function
    # (plan-review-ux finding, Step 1.2).
    assert "emit_boundary_event()" not in out


def test_main_blocks_bash_rm_of_ledger_with_the_ledger_rule(
    monkeypatch, tmp_path, capsys
):
    """Deleting the ledger stays a block here, even though the gate-file guard
    allows deleting its own file."""
    _stdin(
        monkeypatch,
        {
            "tool_name": "Bash",
            "tool_input": {"command": "rm " + _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )

    assert guard.main() == 2
    assert "BLOCKED" in capsys.readouterr().out
    assert [r["matched_rule"] for r in _ledger_rows(tmp_path)] == [
        "ledger-write-blocked"
    ]


def test_main_allows_bash_read_of_ledger(monkeypatch, tmp_path, capsys):
    _stdin(
        monkeypatch,
        {
            "tool_name": "Bash",
            "tool_input": {"command": "tail -20 " + _LEDGER_REL_PATH},
            "cwd": str(tmp_path),
        },
    )
    assert guard.main() == 0
    assert capsys.readouterr().out == ""


def test_main_allows_bash_command_with_no_command_field(monkeypatch, tmp_path, capsys):
    _stdin(monkeypatch, {"tool_name": "Bash", "tool_input": {}, "cwd": str(tmp_path)})
    assert guard.main() == 0
    assert capsys.readouterr().out == ""
