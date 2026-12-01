"""#574 — Python hook contract doc exists with required sections. The
settings-toggle mechanism was retired in #618 (epic #572 close), so its
doc + tests are gone; the contract doc itself survives as historical
reference + the still-authoritative statement of exit codes / stdin /
stderr / authoring rules for shipped Python hooks.

Ported from tests/docs/python_hook_contract_tests.bats (issue #675:
bats -> pytest).

The channel tests pin the rules for what blocks a tool call and what reaches
the model, each in the section that governs the channel.
"""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

CONTRACT = REPO_ROOT / "docs" / "python-hook-contract.md"


@pytest.fixture(scope="module")
def text() -> str:
    return CONTRACT.read_text(encoding="utf-8")


def test_python_hook_contract_file_exists() -> None:
    assert CONTRACT.is_file()


def test_contract_names_stdin_json_schema(text: str) -> None:
    assert re.search(r"^## stdin", text, re.MULTILINE)


def test_contract_names_stdout_format(text: str) -> None:
    assert re.search(r"^## stdout", text, re.MULTILINE)


def test_contract_names_exit_codes(text: str) -> None:
    assert re.search(r"^## Exit codes", text, re.MULTILINE)
    exit_codes = _section(text, "Exit codes")
    assert re.search(r"\b0\b", exit_codes)
    assert re.search(r"\b1\b", exit_codes)
    assert re.search(r"\b2\b", exit_codes)


def test_contract_names_environment_variables(text: str) -> None:
    assert re.search(r"^## Environment variables", text, re.MULTILINE)
    assert "CLAUDE_PROJECT_DIR" in text


def test_contract_names_stderr_conventions(text: str) -> None:
    assert re.search(r"^## stderr", text, re.MULTILINE)


def _section(text: str, heading: str) -> str:
    """The body of one `## heading` section, with whitespace collapsed."""
    found = re.search(
        rf"^## {re.escape(heading)}\n(.*?)(?=^## )", text, re.MULTILINE | re.DOTALL
    )
    assert found, f"no `## {heading}` section followed by another section"
    return " ".join(found.group(1).split())


@pytest.mark.parametrize(
    ("heading", "rule"),
    [
        ("stderr", "On exit 2, stderr is the block reason."),
        (
            "stdout",
            "On `PreToolUse` and `PostToolUse`, the model never sees exit-0 plain text.",
        ),
        (
            "stdout",
            (
                "This plugin reaches the model on those two events only through "
                "`hookSpecificOutput.additionalContext`, `permissionDecisionReason`, "
                "and a block `reason`."
            ),
        ),
        ("Exit codes", "Exit codes other than 0 and 2 do not block."),
    ],
    ids=["exit-2-stderr", "exit-0-unseen", "model-channels", "other-exit-codes"],
)
def test_contract_section_states_channel_rule(
    text: str, heading: str, rule: str
) -> None:
    assert rule in _section(text, heading)


_THREE_RULES = (
    "On exit 2, stderr is the block reason.",
    "On `PreToolUse` and `PostToolUse`, the model never sees exit-0 plain text.",
    "Exit codes other than 0 and 2 do not block.",
)


@pytest.mark.parametrize("rule", _THREE_RULES)
def test_contract_states_each_channel_rule_once(text: str, rule: str) -> None:
    assert " ".join(text.split()).count(rule) == 1


@pytest.mark.parametrize(
    "delivery_rule",
    [
        "`advise(event, lines, once_key=None, notify_user=False, *, payload=None,",
        "`emit_advice()` writes every queued finding as one JSON object",
        "`emit_json(payload)` writes one JSON object and one newline.",
        "`hookSpecificOutput.hookEventName`",
        "`additionalContext` stays under 10,000 characters.",
        "Only a finding that `advise` marks with `notify_user=True` sets it.",
        "at most once for each session and agent id",
        "at most once for each UTC day",
        "State that cannot be read or written never suppresses a warning.",
        "`block()` appends the queued findings to stderr only.",
    ],
    ids=[
        "advise",
        "emit-advice",
        "emit-json",
        "envelope",
        "cap",
        "system-message",
        "session-and-agent-key",
        "daily-key",
        "lost-state",
        "run-that-blocks",
    ],
)
def test_contract_documents_the_warning_helpers_and_delivery_rules(
    text: str, delivery_rule: str
) -> None:
    assert delivery_rule in _section(text, "stdout")


@pytest.mark.parametrize(
    "guidance",
    [
        "To block, return `block()` from `hooks/lib/hook_output.py`",
        "`Ask the user. Do not lift this guard yourself.`",
    ],
    ids=["block-helper", "user-remedy-line"],
)
def test_contract_says_how_to_block(text: str, guidance: str) -> None:
    assert guidance in _section(text, "stderr")


@pytest.mark.parametrize("phrase", ["ADVISORY", "user-visible channel"])
def test_contract_offers_no_plain_text_advisory_channel(text: str, phrase: str) -> None:
    assert phrase not in text


def test_contract_names_python_authoring_rules(text: str) -> None:
    assert re.search(r"^## Python authoring rules", text, re.MULTILINE)
    rules = _section(text, "Python authoring rules")
    assert "stdlib" in rules.lower()
    assert re.search(r"3\.10", rules)


@pytest.mark.parametrize(
    "exempt_class",
    [
        "protocol JSON",
        "`bash_regulator.py --explain`",
        "fallback `block()` in `stryker_xunit_shim_guard.py`",
        "stderr diagnostics about the hook's own failure",
        "telemetry consent notice",
    ],
    ids=["protocol-json", "explain", "stryker-fallback", "own-failure", "consent"],
)
def test_contract_names_every_class_exempt_from_the_stdout_ban(
    text: str, exempt_class: str
) -> None:
    assert exempt_class.lower() in _section(text, "stdout").lower()


def test_contract_states_the_write_ban_as_stdout_only(text: str) -> None:
    stdout = _section(text, "stdout")

    assert "Do not call `print` or `sys.stdout.write`" in stdout
    assert "does not ban writes to stderr" in stdout
    assert "The only exempt writes are" not in stdout
