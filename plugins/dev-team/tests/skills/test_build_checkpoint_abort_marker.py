"""skills/build/SKILL.md's abort-on-cheap-blocker wiring names a script, CLI
modes, and functions that exist.

The redispatch/merge/no-pass-without-redispatch behavior itself is proven by
tests/scripts/test_checkpoint_abort.py, which exercises the real
`merge_findings` and `compute_round_outcome` functions. This file checks that
the procedure text instructing `/build` to follow that behavior names a
`checkpoint_abort.py` that exists, in both checkpoint sub-steps, and that the
shared block's two CLI calls use `--mode` values and flags the script lists.

The full "Abort check (#2168)" rule is stated once, in a shared block after
sub-step 6, the same convention "Verification-mode re-dispatch (#1628)" and
"Round-ledger termination rules (#1625)" follow.
"""

from __future__ import annotations

import ast
import re

from skill_doc_helpers import PLUGIN_ROOT, assert_flags_listed, help_text

from _repo_root import REPO_ROOT

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "build" / "SKILL.md"

_STEP4_START = "- **complex**:"
_STEP4_END = "- If no complexity is specified"
_STEP6_START = "6. **Slice review checkpoint (batched).**"
_ABORT_SHARED_START = (
    "**Abort check (#2168) — applies to both checkpoint fix loops above "
    "(sub-steps 4 and 6).**"
)
_ABORT_SHARED_END = "**Verification-mode re-dispatch (#1628)"


def _skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"marker not found: {start!r}"
    after_start = text.split(start, 1)[1]
    assert end in after_start, f"marker not found: {end!r}"
    return after_start.split(end, 1)[0]


def _step4_section(text: str) -> str:
    return _section(text, _STEP4_START, _STEP4_END)


def _step6_section(text: str) -> str:
    return _section(text, _STEP6_START, _ABORT_SHARED_START)


def _abort_shared_section(text: str) -> str:
    return _section(text, _ABORT_SHARED_START, _ABORT_SHARED_END)


_MODE_CALL = re.compile(
    r'python3 "?\$\{?CLAUDE_PLUGIN_ROOT\}?/(scripts/checkpoint_abort\.py)"?'
    r"\s+--mode\s+(\w+)\s+(--[a-z-]+)"
)


def _documented_mode_call(mode: str) -> tuple[str, str]:
    """The `(script path, flag)` of the shared block's `--mode <mode>` call."""
    calls = [
        (script, flag)
        for script, call_mode, flag in _MODE_CALL.findall(
            _abort_shared_section(_skill_text())
        )
        if call_mode == mode
    ]
    assert len(calls) == 1, f"expected one documented --mode {mode} call"
    return calls[0]


def _functions_defined_in(script: str) -> set[str]:
    tree = ast.parse((PLUGIN_ROOT / script).read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}


def _assert_mode_call_matches_the_script(mode: str, function: str) -> None:
    script, flag = _documented_mode_call(mode)
    assert_flags_listed(script, "", ["--mode", flag])
    choices = re.search(r"--mode \{([^}]*)\}", help_text(script))
    assert choices, f"{script} --help lists no --mode choices"
    assert mode in choices.group(1).split(",")
    assert function in _abort_shared_section(_skill_text())
    assert function in _functions_defined_in(script)


def _documented_abort_script() -> str:
    script, _ = _documented_mode_call("merge")
    return script


def test_step4_complex_checkpoint_names_the_checkpoint_abort_script_that_exists() -> (
    None
):
    assert "checkpoint_abort.py" in _step4_section(_skill_text())
    assert (PLUGIN_ROOT / _documented_abort_script()).is_file()


def test_step6_slice_checkpoint_names_the_checkpoint_abort_script_that_exists() -> None:
    assert "checkpoint_abort.py" in _step6_section(_skill_text())
    assert (PLUGIN_ROOT / _documented_abort_script()).is_file()


def test_abort_check_rule_is_stated_once_in_a_shared_block() -> None:
    text = _skill_text()
    assert text.count(_ABORT_SHARED_START) == 1, (
        "the Abort check (#2168) rule must be stated exactly once, in a "
        "shared block scoped to both checkpoint fix loops -- not duplicated "
        "inline in sub-steps 4 and 6"
    )


def test_shared_abort_check_merge_call_uses_a_mode_and_flag_the_script_lists() -> None:
    _assert_mode_call_matches_the_script("merge", "merge_findings")


def test_shared_abort_check_outcome_call_uses_a_mode_and_flag_the_script_lists() -> (
    None
):
    _assert_mode_call_matches_the_script("outcome", "compute_round_outcome")


def test_the_dispatch_waves_script_the_scope_note_names_exists() -> None:
    assert "dispatch_waves.py" in _skill_text()
    assert (
        PLUGIN_ROOT / "skills" / "code-review" / "scripts" / "dispatch_waves.py"
    ).is_file()
