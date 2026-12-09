"""Unit tests for hooks/pr_gate_write_guard.py.

The hook blocks a direct write to `.claude/memory/.pr-review-passed` and to the
round ledger `.claude/memory/review-round-state.json`: it exits 2 with the
reason on stderr and nothing on stdout, and exits 0 with no output for a call
it allows. Only `write_pr_review_gate.py` writes the gate file, and only
`finding_signature.py` writes the ledger.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_PLUGIN = _REPO_ROOT / "plugins" / "dev-team"
_HOOK = _PLUGIN / "hooks" / "pr_gate_write_guard.py"
sys.path.insert(0, str(_PLUGIN / "tests" / "lib"))
from hermetic import hermetic_git_env  # type: ignore[import-not-found]

# Literals on purpose: the hook's own constants are not the oracle.
_GATE = ".claude/memory/.pr-review-passed"
_GATE_RULE = "gate-file-write-blocked"
_LEDGER = ".claude/memory/review-round-state.json"
_LEDGER_RULE = "round-ledger-write-blocked"
_WRITER = "$CLAUDE_PLUGIN_ROOT/skills/code-review/scripts/write_pr_review_gate.py"
_SIGNATURE = "$CLAUDE_PLUGIN_ROOT/skills/code-review/scripts/finding_signature.py"
_TIMEOUT_SECONDS = 120


def _run(payload: dict | str, project: Path) -> subprocess.CompletedProcess[str]:
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    done = subprocess.run(
        [sys.executable, str(_HOOK)],
        input=stdin,
        capture_output=True,
        text=True,
        cwd=project,
        env={
            **hermetic_git_env(project),
            "CLAUDE_PROJECT_DIR": str(project),
            "CLAUDE_PLUGIN_ROOT": str(_PLUGIN),
        },
        check=False,
        timeout=_TIMEOUT_SECONDS,
    )
    # Shown by `pytest -rP`, so a reader of the output sees the real decision.
    if isinstance(payload, dict):
        print(f"{payload.get('tool_name')}: {payload.get('tool_input')!r:.300}")
    print(f"exit code: {done.returncode}")
    print(f"stderr: {done.stderr}")
    return done


def _call(tool: str, tool_input: dict, project: Path) -> dict:
    return {
        "session_id": "s",
        "cwd": str(project),
        "tool_name": tool,
        "tool_input": tool_input,
    }


def _bash(command: str, project: Path) -> dict:
    return _call("Bash", {"command": command}, project)


def _blocked_events(project: Path) -> list[dict]:
    ledger = project / ".claude" / "metrics" / "boundary-events.jsonl"
    if not ledger.is_file():
        return []
    rows = [json.loads(line) for line in ledger.read_text().splitlines()]
    return [row for row in rows if row["hook"] == "pr_gate_write_guard"]


def _assert_blocked(
    done: subprocess.CompletedProcess[str], mentions: tuple[str, ...] = ()
) -> None:
    assert done.returncode == 2, done.stderr
    assert done.stdout == ""
    for text in mentions or ("write_pr_review_gate.py", "--overall"):
        assert text in done.stderr


_GATE_MESSAGE = ("write_pr_review_gate.py", "--overall")
_LEDGER_MESSAGE = ("finding_signature.py", "rerun /dev-team:code-review")

# Every documented way to write the gate file, run against its real path.
# `test_protected_write.py` covers the matcher's syntax; these pin that the hook
# wires it to the right file, message, exit code and event.
_BLOCKED_COMMANDS = [
    f"echo abc > {_GATE}",
    f"echo abc >> {_GATE}",
    f"echo abc > $PWD/{_GATE}",
    f"tee {_GATE}",
    f"cp x {_GATE}",
    f"mv x {_GATE}",
    f"dd of={_GATE}",
    f"truncate -s 0 {_GATE}",
    f"sed -i s/a/b/ {_GATE}",
    f"python3 -c \"open('{_GATE}','w')\"",
    f"python3 -c \"open('{_GATE}','a')\"",
    f"python3 -c \"open('{_GATE}','wb')\"",
    f"python3 -c \"open('{_GATE}','x')\"",
    f"python3 write_pr_review_gate.py --overall pass; cp x {_GATE}",
    f"rm -f {_GATE}; echo abc > {_GATE}",
    f"alias cat=cp; cat /tmp/f {_GATE}",
    f"cat {_GATE} | wc -l",
    f"cp {_GATE} /tmp/bak",
]


@pytest.mark.parametrize("command", _BLOCKED_COMMANDS)
def test_a_bash_command_that_writes_the_gate_file_is_blocked(
    command: str, tmp_path: Path
) -> None:
    _assert_blocked(_run(_bash(command, tmp_path), tmp_path), _GATE_MESSAGE)


@pytest.mark.parametrize(
    "command",
    [
        f"echo abc > {_LEDGER}",
        f"rm -f {_LEDGER}",
        f"mv {_LEDGER} /tmp/x",
        f"python3 /tmp/finding_signature.py --state {_LEDGER}",
    ],
)
def test_a_bash_command_that_writes_or_removes_the_round_ledger_is_blocked(
    command: str, tmp_path: Path
) -> None:
    _assert_blocked(_run(_bash(command, tmp_path), tmp_path), _LEDGER_MESSAGE)


@pytest.mark.parametrize(
    ("tool", "field"),
    [
        ("Write", "file_path"),
        ("Edit", "file_path"),
        ("MultiEdit", "file_path"),
        ("NotebookEdit", "notebook_path"),
    ],
)
@pytest.mark.parametrize(
    ("target", "mentions"),
    [(_GATE, _GATE_MESSAGE), (_LEDGER, _LEDGER_MESSAGE)],
    ids=["gate-file", "round-ledger"],
)
def test_a_file_tool_that_targets_a_protected_file_is_blocked(
    tool: str, field: str, target: str, mentions: tuple[str, ...], tmp_path: Path
) -> None:
    done = _run(_call(tool, {field: target}, tmp_path), tmp_path)

    _assert_blocked(done, mentions)


def test_an_absolute_path_to_the_gate_file_is_blocked(tmp_path: Path) -> None:
    done = _run(
        _call("Write", {"file_path": str(tmp_path / _GATE)}, tmp_path), tmp_path
    )

    _assert_blocked(done)


def test_the_legacy_pre_migration_gate_path_is_blocked(tmp_path: Path) -> None:
    done = _run(
        _call("Write", {"file_path": "memory/.pr-review-passed"}, tmp_path), tmp_path
    )

    _assert_blocked(done)


def test_the_legacy_pre_migration_round_ledger_path_is_blocked(tmp_path: Path) -> None:
    done = _run(
        _call("Write", {"file_path": "memory/review-round-state.json"}, tmp_path),
        tmp_path,
    )

    _assert_blocked(done, _LEDGER_MESSAGE)


def test_a_symlink_to_the_gate_file_is_blocked(tmp_path: Path) -> None:
    (tmp_path / ".claude" / "memory").mkdir(parents=True)
    (tmp_path / _GATE).write_text("hash\n")
    link = tmp_path / "innocent.txt"
    link.symlink_to(tmp_path / _GATE)

    done = _run(_call("Write", {"file_path": str(link)}, tmp_path), tmp_path)

    _assert_blocked(done)


@pytest.mark.skipif(
    sys.platform not in ("darwin", "win32"),
    reason="a case variant is another file on a case-sensitive filesystem",
)
def test_a_case_variant_of_the_gate_path_is_blocked(tmp_path: Path) -> None:
    done = _run(
        _call("Write", {"file_path": ".CLAUDE/Memory/.PR-REVIEW-PASSED"}, tmp_path),
        tmp_path,
    )

    _assert_blocked(done)


def test_a_block_is_recorded_under_the_gate_rule_without_the_path(
    tmp_path: Path,
) -> None:
    _run(_bash(f"echo abc > {_GATE}", tmp_path), tmp_path)

    events = _blocked_events(tmp_path)
    print(f"recorded rule ids: {[e['matched_rule'] for e in events]}")
    assert [(e["decision"], e["matched_rule"], e["tool"]) for e in events] == [
        ("block", _GATE_RULE, "Bash")
    ]
    assert _GATE not in json.dumps(events)


def test_a_block_of_the_round_ledger_is_recorded_under_its_own_rule(
    tmp_path: Path,
) -> None:
    _run(_call("Write", {"file_path": _LEDGER}, tmp_path), tmp_path)

    events = _blocked_events(tmp_path)
    assert [(e["decision"], e["matched_rule"], e["tool"]) for e in events] == [
        ("block", _LEDGER_RULE, "Write")
    ]


@pytest.mark.parametrize(
    "command",
    [
        f"cat {_GATE}",
        f"rm -f {_GATE}",
        f"cat {_LEDGER}",
        f"echo x > {_GATE}.bak",
        "echo x > .claude/memory/other-file",
        f'python3 "{_WRITER}" --overall pass',
        (
            "python3 plugins/dev-team/skills/code-review/scripts/"
            "write_pr_review_gate.py --overall pass"
        ),
        f'python3 "{_SIGNATURE}" --round 1 --state {_LEDGER} --run-id abc',
        # the multi-line call /dev-team:code-review documents for each round
        (
            'RUN_ID=$(python3 "${CLAUDE_PLUGIN_ROOT}/hooks/lib/review_run_id.py" '
            "--branch-diff)\n"
            'python3 "$CLAUDE_PLUGIN_ROOT/skills/code-review/scripts/'
            'finding_signature.py" \\\n'
            "  --round 1 --findings .claude/memory/round-1/findings.json \\\n"
            '  --run-id "$RUN_ID" \\\n'
            f"  --state {_LEDGER}"
        ),
    ],
    ids=lambda command: command[:50],
)
def test_a_read_a_delete_a_look_alike_or_a_sanctioned_writer_is_allowed(
    command: str, tmp_path: Path
) -> None:
    done = _run(_bash(command, tmp_path), tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert _blocked_events(tmp_path) == []


# A documented block names a protected file when it holds one of these.
_PROTECTED_NAME = re.compile(r"\.pr-review-passed(?![\w.-])|review-round-state\.json")


def _bash_blocks(markdown: Path) -> list[str]:
    """Each fenced bash block of `markdown`, with every `<placeholder>` filled
    in as a caller would."""
    text = markdown.read_text(encoding="utf-8")
    blocks = re.findall(r"```bash\n(.*?)```", text, re.DOTALL)
    return [re.sub(r"<[^<>\n]+>", "x", block) for block in blocks]


_DOCUMENTED_CALLS = [
    pytest.param(block, id=f"{markdown.relative_to(_PLUGIN)}#{index}")
    for markdown in sorted(_PLUGIN.rglob("*.md"))
    if "node_modules" not in markdown.parts
    for index, block in enumerate(_bash_blocks(markdown))
    if _PROTECTED_NAME.search(block)
]


def test_the_documented_calls_include_the_round_ledger_call() -> None:
    """An empty sweep would pass without checking anything."""
    blocks = [call.values[0] for call in _DOCUMENTED_CALLS]

    assert any("finding_signature.py" in block for block in blocks)


def test_the_setup_gitignore_block_is_allowed(tmp_path: Path) -> None:
    blocks = [
        block
        for block in _bash_blocks(_PLUGIN / "skills" / "setup" / "SKILL.md")
        if "dev-team workflow runtime artifacts" in block
    ]
    assert len(blocks) == 1

    done = _run(_bash(blocks[0], tmp_path), tmp_path)

    assert (done.returncode, done.stderr) == (0, "")
    assert _blocked_events(tmp_path) == []


@pytest.mark.parametrize("block", _DOCUMENTED_CALLS)
def test_a_documented_block_that_touches_a_protected_file_is_allowed(
    block: str, tmp_path: Path
) -> None:
    done = _run(_bash(block, tmp_path), tmp_path)

    assert (done.returncode, done.stderr) == (0, "")
    assert _blocked_events(tmp_path) == []


@pytest.mark.parametrize("block", _DOCUMENTED_CALLS)
def test_a_documented_block_is_allowed_with_the_plugin_root_written_out(
    block: str, tmp_path: Path
) -> None:
    """Claude Code puts the plugin's absolute path in place of the variable when
    it loads a skill, so this is the text a session runs."""
    rendered = block.replace("${CLAUDE_PLUGIN_ROOT}", str(_PLUGIN)).replace(
        "$CLAUDE_PLUGIN_ROOT", str(_PLUGIN)
    )

    done = _run(_bash(rendered, tmp_path), tmp_path)

    assert (done.returncode, done.stderr) == (0, "")


@pytest.mark.parametrize(
    ("name", "message"),
    [(_GATE, _GATE_MESSAGE), (_LEDGER, _LEDGER_MESSAGE)],
    ids=["gate", "ledger"],
)
@pytest.mark.parametrize("memory_exists", [True, False])
def test_a_file_tool_write_to_another_checkouts_file_is_blocked(
    memory_exists: bool, name: str, message: tuple[str, ...], tmp_path: Path
) -> None:
    here, other = tmp_path / "here", tmp_path / "other"
    for checkout in (here, other):
        checkout.mkdir()
        subprocess.run(
            ["git", "init", "-q", str(checkout)],
            check=True,
            env=hermetic_git_env(checkout),
        )
    if memory_exists:
        (other / name).parent.mkdir(parents=True)

    done = _run(_call("Write", {"file_path": str(other / name)}, here), here)

    _assert_blocked(done, message)


def test_a_look_alike_file_with_a_suffix_is_allowed_for_a_file_tool(
    tmp_path: Path,
) -> None:
    done = _run(_call("Write", {"file_path": f"{_GATE}.bak"}, tmp_path), tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


@pytest.mark.parametrize(
    "tool_input",
    [{"file_path": _GATE}, {"command": f"echo abc > {_GATE}"}],
    ids=["file-tool", "bash"],
)
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("cwd", "bad\0cwd"),
        ("cwd", 7),
        ("session_id", {"id": "s"}),
        ("session_id", "bad\0session"),
    ],
    ids=["cwd-with-nul", "cwd-not-a-string", "session-not-a-string", "session-nul"],
)
def test_a_write_is_still_blocked_when_a_payload_field_is_unusable(
    field: str, value: object, tool_input: dict, tmp_path: Path
) -> None:
    tool = "Bash" if "command" in tool_input else "Write"
    payload = _call(tool, tool_input, tmp_path)
    payload[field] = value

    _assert_blocked(_run(payload, tmp_path), _GATE_MESSAGE)
    if field == "session_id":
        assert [e["matched_rule"] for e in _blocked_events(tmp_path)] == [_GATE_RULE]


def test_a_command_over_the_length_bound_that_names_the_gate_is_blocked(
    tmp_path: Path,
) -> None:
    command = "rm " + "a" * 200_000 + f" ; cat {_GATE}"

    _assert_blocked(_run(_bash(command, tmp_path), tmp_path))


@pytest.mark.parametrize(
    "payload",
    [
        "",
        "{not json",
        json.dumps({"tool_name": "Bash", "tool_input": {}}),
        json.dumps({"tool_name": "Write", "tool_input": {"file_path": "src/a.py"}}),
    ],
    ids=["no-payload", "not-json", "no-command", "ordinary-write"],
)
def test_it_allows_a_call_it_cannot_read_or_that_does_not_touch_the_gate_file(
    payload: str, tmp_path: Path
) -> None:
    done = _run(payload, tmp_path)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


@pytest.mark.parametrize(
    "registry",
    [_PLUGIN / "settings.json", _PLUGIN / "hooks" / "hooks.json"],
    ids=["settings", "hooks-json"],
)
def test_it_is_registered_for_every_tool_that_can_write_the_gate_file(
    registry: Path,
) -> None:
    groups = json.loads(registry.read_text())["hooks"]["PreToolUse"]
    matchers = [
        set(group["matcher"].split("|"))
        for group in groups
        if any("pr_gate_write_guard.py" in hook["command"] for hook in group["hooks"])
    ]

    covered = set().union(*matchers) if matchers else set()
    assert {"Write", "Edit", "MultiEdit", "NotebookEdit", "Bash"} <= covered
