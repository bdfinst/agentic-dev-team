"""skills/build/SKILL.md's ledger-scoped dispatch block agrees with the code it
names.

The skip/fail-closed behavior itself is proven by
`tests/scripts/test_verdict_scope.py`. This file checks that the shared block
instructing `/build`'s checkpoints to emit the scope marker and consult the
ledger documents a marker line that `review_verdicts.parse_scope_marker` reads,
names a recorder hook that exists, calls `verdict_scope.py` with flags it lists
and output keys it emits, and names a `--backstop-review` value that the
skill's `argument-hint` declares.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

from skill_doc_helpers import (
    PLUGIN_ROOT,
    assert_flags_listed,
    frontmatter_fields,
    option_flags,
)

from _repo_root import REPO_ROOT

_LIB_DIR = REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from review_verdicts import SCOPE_MARKER_PREFIX, parse_scope_marker

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "build" / "SKILL.md"

_SHARED_START = (
    "**Ledger-scoped dispatch (#2167) — applies to both checkpoint fix loops "
    "above (sub-steps 4 and 6).**"
)
_SHARED_END = "**Verification-mode re-dispatch (#1628)"
_VERDICT_SCOPE_CALL = re.compile(
    r'python3 "?\$\{?CLAUDE_PLUGIN_ROOT\}?/(scripts/verdict_scope\.py)"?(.*)'
)
_SCRIPT_TIMEOUT_SECONDS = 60


def _skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"marker not found: {start!r}"
    after_start = text.split(start, 1)[1]
    assert end in after_start, f"marker not found: {end!r}"
    return after_start.split(end, 1)[0]


def _shared_section(text: str) -> str:
    return _section(text, _SHARED_START, _SHARED_END)


def test_ledger_scoped_dispatch_rule_is_stated_once_in_a_shared_block() -> None:
    text = _skill_text()
    assert text.count(_SHARED_START) == 1, (
        "the Ledger-scoped dispatch (#2167) rule must be stated exactly "
        "once, in a shared block scoped to both checkpoint fix loops"
    )


def test_shared_block_marker_template_parses_as_a_scope_marker_with_an_existing_recorder() -> (
    None
):
    section = _shared_section(_skill_text())
    template = re.search(rf"`({re.escape(SCOPE_MARKER_PREFIX)}[^`]*)`", section)
    assert template, "the shared block shows no scope marker template"
    paths = iter(["src/a.py", "tests/b.py"])
    rendered = re.sub(r"<path>", lambda _: next(paths), template.group(1))
    assert parse_scope_marker(rendered.removesuffix(", ...")) == [
        "src/a.py",
        "tests/b.py",
    ]
    hooks = re.findall(r"hooks/[\w/]+\.py", section)
    assert "hooks/review_verdict_recorder.py" in hooks
    for hook in hooks:
        assert (PLUGIN_ROOT / hook).is_file(), f"missing {hook}"


def test_shared_block_verdict_scope_call_uses_flags_and_output_keys_the_script_has(
    tmp_path,
) -> None:
    section = _shared_section(_skill_text())
    ((script, args),) = _VERDICT_SCOPE_CALL.findall(section)
    flags = option_flags(args)
    assert {"--root", "--lens-files"} <= flags
    assert_flags_listed(script, "", flags)
    prose = re.sub(r"```.*?```", "", section, flags=re.DOTALL)
    spans = re.findall(r"`([^`]+)`", prose)
    documented = {
        key
        for key in ("toDispatch", "fullySkippedLenses")
        if any(re.fullmatch(rf"{key}(\[.*\])?", span) for span in spans)
    }
    assert documented == {"toDispatch", "fullySkippedLenses"}
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_ROOT / script),
            "--root",
            str(tmp_path),
            "--lens-files",
            json.dumps({"correctness-review": ["src/a.py"]}),
        ],
        capture_output=True,
        text=True,
        timeout=_SCRIPT_TIMEOUT_SECONDS,
        check=True,
    )
    assert documented <= set(json.loads(proc.stdout))


def test_shared_block_backstop_flag_is_a_value_the_skills_argument_hint_declares() -> (
    None
):
    named = set(re.findall(r"--backstop-review=\w+", _shared_section(_skill_text())))
    hint = frontmatter_fields(_skill_text())["argument-hint"]
    assert named
    assert named <= set(re.findall(r"--backstop-review=\w+", hint))
