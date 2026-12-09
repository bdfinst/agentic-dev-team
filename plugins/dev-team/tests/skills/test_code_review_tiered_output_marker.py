"""code-review/SKILL.md + output-format.md's tiered findings wiring agrees with
`render_tiered_findings.py`.

`render_tiered_findings.py` is only useful once `/code-review` step 7's
prose-mode path calls it instead of listing each finding's full message inline,
and once `--expand` is a documented, user-facing flag. This module checks:

1. `--expand <finding-id>|all` is documented in the Parse Arguments table and
   the `argument-hint` frontmatter the way the script's CLI takes it.
2. Step 7's prose-mode path calls the script with flags it lists, and relays
   the message it prints for an unknown finding id.
3. `/code-review` has no standalone script that builds the aggregated `--json`
   object or `./corrections/*.json` for the non-sliced path (steps 5/7/8 are
   prose in SKILL.md, not a callable module), so there is nothing to diff
   byte-for-byte before and after. The mechanical proof is therefore at the
   text level: the `--json` branch (step 7) and step 8 contain no reference to
   `render_tiered_findings.py` or `--expand`, so `--json --expand <id>` is
   governed by the same branch text as plain `--json`.
"""

from __future__ import annotations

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

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"),
)

import render_tiered_findings as rtf

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "SKILL.md"
OUTPUT_FORMAT = (
    REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "output-format.md"
)

_PARSE_ARGS_HEADING = "## Parse Arguments"
_STEP_7_HEADING = "### 7. Generate report"
_STEP_8_HEADING = "### 8. Save correction prompts for remaining issues"
_STEP_9_HEADING = "### 9. Write pre-commit gate file"
_PROSE_BRANCH_MARKER = "Otherwise (no `--json`):"
_RENDER_SCRIPT = "skills/code-review/scripts/render_tiered_findings.py"
_RENDER_CALL = re.compile(
    r'python3 "\$CLAUDE_PLUGIN_ROOT/([^"]+render_tiered_findings\.py)"(.*)'
)
_SCRIPT_TIMEOUT_SECONDS = 60


def _skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"heading not found: {start!r}"
    after = text.split(start, 1)[1]
    assert end in after, f"heading not found after {start!r}: {end!r}"
    return after.split(end, 1)[0]


def _parse_arguments_section() -> str:
    text = _skill_text()
    return _section(text, _PARSE_ARGS_HEADING, "## Progress tracking")


def _step_7_section() -> str:
    text = _skill_text()
    return _section(text, _STEP_7_HEADING, _STEP_8_HEADING)


def _step_8_section() -> str:
    text = _skill_text()
    return _section(text, _STEP_8_HEADING, _STEP_9_HEADING)


def _step_7_json_branch() -> str:
    """Step 7's `--json` branch only -- everything before the prose-mode
    marker. This is the text `/pr --json` and any other `--json` caller's
    behavior is governed by."""
    section = _step_7_section()
    assert _PROSE_BRANCH_MARKER in section
    return section.split(_PROSE_BRANCH_MARKER, 1)[0]


def _step_7_prose_branch() -> str:
    section = _step_7_section()
    assert _PROSE_BRANCH_MARKER in section
    return section.split(_PROSE_BRANCH_MARKER, 1)[1]


# --- 1. --expand documented in Parse Arguments and argument-hint -----------


def test_expand_flag_row_in_parse_arguments_table_matches_the_script_cli() -> None:
    rows = re.findall(
        r"^\| `(--expand [^`]*)` \|", _parse_arguments_section(), re.MULTILINE
    )
    assert rows == [f"--expand <finding-id>|{rtf.EXPAND_ALL}"]
    assert_flags_listed(_RENDER_SCRIPT, "", ["--expand"])


def test_argument_hint_frontmatter_takes_expand_the_way_the_script_does() -> None:
    hint = frontmatter_fields(_skill_text())["argument-hint"]
    match = re.search(r"\[--expand ([^\]]+)\]", hint)
    assert match, "argument-hint does not declare --expand"
    assert match.group(1) == f"<finding-id>|{rtf.EXPAND_ALL}"


# --- 2. Step 7 prose-mode path wired to render_tiered_findings.py ----------


def test_prose_branch_calls_the_script_with_flags_it_lists() -> None:
    ((script, args),) = _RENDER_CALL.findall(_step_7_prose_branch())
    assert (PLUGIN_ROOT / script).is_file()
    flags = option_flags(args)
    assert {"--findings", "--expand"} <= flags
    assert_flags_listed(script, "", flags)


def test_prose_branch_relays_the_message_the_script_prints_for_an_unknown_id(
    tmp_path,
) -> None:
    relayed = re.search(r'"([^"]*not found)" message', _step_7_prose_branch())
    assert relayed, "the prose branch quotes no unknown-id message"
    findings = tmp_path / "findings.json"
    findings.write_text("[]", encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_ROOT / _RENDER_SCRIPT),
            "--findings",
            str(findings),
            "--expand",
            "no-such-finding",
        ],
        capture_output=True,
        text=True,
        timeout=_SCRIPT_TIMEOUT_SECONDS,
        cwd=tmp_path,
        check=False,
    )
    assert proc.returncode != 0
    assert relayed.group(1) in proc.stderr


# --- 4. Golden-file-equivalent proof: --json branch and step 8 untouched ---


# contract-pin: command: /code-review --json branch must never call render_tiered_findings.py, so the stdout JSON that /pr's quality gate parses stays unchanged
def test_json_branch_never_mentions_render_tiered_findings() -> None:
    """The `--json` branch (this step's other branch) must never call into
    the tiered-rendering script -- this is what makes `--expand` a no-op
    under `--json` *structurally*, not by a flag check anywhere."""
    json_branch = _step_7_json_branch()
    assert "render_tiered_findings" not in json_branch


# contract-pin: command: /code-review --json branch must never take --expand, so the stdout JSON that /pr's quality gate parses stays unchanged
def test_json_branch_never_mentions_expand() -> None:
    """No reference to `--expand` anywhere in the `--json` branch's own
    text -- proof by construction that `--json --expand <id>` and plain
    `--json` are governed by the exact same branch text, hence identical
    output, since there is no unconsumed script or callable module for this
    non-sliced path to diff byte-for-byte (see module docstring)."""
    json_branch = _step_7_json_branch()
    assert "--expand" not in json_branch


# contract-pin: command: /code-review --json prints the aggregated JSON as the only stdout output; /pr's quality gate captures it with RESULT=$(...) and reads overall/status
def test_json_branch_still_states_json_is_the_only_stdout_output() -> None:
    """Pin that this step's pre-existing `--json` contract text survived
    this change unweakened."""
    json_branch = _step_7_json_branch()
    assert "the JSON object is the ONLY thing printed to stdout" in json_branch
    assert "non-negotiable" in json_branch


# contract-pin: command: step 8 writes the ./corrections/*.json files that /apply-fixes reads, so it must not route through render_tiered_findings.py or --expand
def test_step_8_never_mentions_render_tiered_findings_or_expand() -> None:
    """Step 8 (`./corrections/*.json`) is untouched by this change: no
    reference to the tiered-rendering script or to `--expand` anywhere in
    its text."""
    step_8 = _step_8_section()
    assert "render_tiered_findings" not in step_8
    assert "--expand" not in step_8


# contract-pin: command: a /code-review --json run writes no ./corrections/*.json; /pr's quality gate calls --json and expects stdout only
def test_step_8_still_skips_entirely_under_json() -> None:
    step_8 = _step_8_section()
    assert "Skip this entire step if `--json` was set." in step_8


# --- output-format.md: tiered shape is the new canonical template ----------


def test_output_format_shows_tier1_example_using_real_expand_hint_constant() -> None:
    """Tie the doc's example directly to the script's own `EXPAND_HINT`
    constant, rather than a hand-typed string that could silently drift
    from the actual rendered output."""
    text = OUTPUT_FORMAT.read_text(encoding="utf-8")
    assert rtf.EXPAND_HINT in text


def test_output_format_names_the_script_and_only_module_attributes_that_exist() -> None:
    text = OUTPUT_FORMAT.read_text(encoding="utf-8")
    attributes = set(re.findall(r"render_tiered_findings\.([A-Z][A-Z_]+)", text))
    assert "CLEAN_PASS_SUMMARY" in attributes
    for name in attributes:
        assert hasattr(rtf, name), f"output-format.md names missing {name}"
    scripts = set(re.findall(r"scripts/render_tiered_findings\.py", text))
    assert scripts
    assert (PLUGIN_ROOT / _RENDER_SCRIPT).is_file()


# contract-pin: command: output-format.md states that --json output and the ./corrections/*.json files /apply-fixes reads are unaffected by tiered rendering
def test_output_format_states_json_and_corrections_unaffected() -> None:
    text = OUTPUT_FORMAT.read_text(encoding="utf-8")
    section = text.split("## Code Review Summary report", 1)[1]
    assert "no-op under `--json`" in section
    assert "corrections/*.json" in section
