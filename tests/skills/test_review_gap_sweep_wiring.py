"""Wiring of the `--deep` gap sweep into the skill, its reference, the output
format, and the process doc.

`gap_sweep.py` has its own tests under `plugins/dev-team/tests/scripts/`. This
file pins only what other files or the model read as a contract: the script
names in call order, the flags the reference passes, the literals the model
must follow, the field names, and the section headings. It does not pin
sentence wording. Constants and summary sentences come from `gap_sweep.py`
itself, so a change there fails here.
"""

from __future__ import annotations

import importlib.util
import re

import pytest
from skill_doc_helpers import (
    PLUGIN_ROOT,
    assert_flags_listed,
    documented_invocations,
    section,
)

SKILL_DIR = PLUGIN_ROOT / "skills" / "code-review"
SKILL = SKILL_DIR / "SKILL.md"
REFERENCE = SKILL_DIR / "references" / "gap-sweep.md"
OUTPUT_FORMAT = SKILL_DIR / "output-format.md"
PROCESS_DOC = PLUGIN_ROOT / "docs" / "code-review-process.md"
SCRIPT = SKILL_DIR / "scripts" / "gap_sweep.py"
SCRIPT_UNDER_PLUGIN = "skills/code-review/scripts/gap_sweep.py"


@pytest.fixture(scope="module")
def skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def reference_text() -> str:
    return REFERENCE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def output_format_text() -> str:
    return OUTPUT_FORMAT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def gap_sweep():
    """`gap_sweep.py` loaded by path. Its own import shim adds the scripts
    directory to `sys.path` so it can reach its sibling modules."""
    spec = importlib.util.spec_from_file_location("gap_sweep", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _skill_step(skill_text: str, heading: str) -> str:
    """One skill step, from its heading to the next `###` or `####` heading."""
    return section(skill_text, rf"^#{{3,4}} {heading}", boundary_pattern=r"^#{3,4} ")


def _assert_in_order(text: str, names: list[str]) -> None:
    """Each name's first occurrence appears after the previous name's."""
    for name in names:
        assert name in text, f"{name!r} is missing"
    positions = [text.index(name) for name in names]
    assert positions == sorted(positions), f"names out of order: {names}"
    assert len(set(positions)) == len(positions)


# ---------------------------------------------------------------- skill wiring


# contract-pin: command: Step 5d names the gap-sweep reference, round 1, and the no-`--deep` skip, and loads the sweep before the refute pass
def test_skill_step_5d_runs_the_sweep_in_round_1_before_the_refute_pass(
    skill_text: str,
) -> None:
    body = _skill_step(skill_text, r"5d\.")
    for name in ("references/gap-sweep.md", "round 1", "Skipped without"):
        assert name in body, f"step 5d must contain {name!r}"
    _assert_in_order(body, ["gap-sweep.md", "refute-pass.md"])


# contract-pin: command: the --deep row of the argument table names the gap sweep
def test_skill_deep_argument_row_names_the_gap_sweep(skill_text: str) -> None:
    rows = re.findall(r"^\| `--deep` \|.*$", skill_text, re.MULTILINE)
    assert len(rows) == 1
    assert "gap sweep" in rows[0].lower()


# contract-pin: schema-field: Step 7 takes gapSweep from round 1's applied.json, and reports a skipped sweep from its marker file
def test_skill_step_7_takes_gap_sweep_from_round_1_applied(skill_text: str) -> None:
    step = _skill_step(skill_text, r"7\. Generate report")
    for name in ("gapSweep", "round-1/applied.json", "gap-sweep-skipped.txt"):
        assert name in step, f"step 7 must contain {name!r}"


# contract-pin: path: Step 5d names round-1/aggregate.json as the aggregate for steps 6 to 9 when the refute pass is skipped
def test_skill_step_5d_names_the_round_1_aggregate_for_a_skipped_refute_pass(
    skill_text: str,
) -> None:
    assert "round-1/aggregate.json" in _skill_step(skill_text, r"5d\.")


# ---------------------------------------------------------------- reference


# contract-pin: command: the reference's script and agent names in call order, then the refute pass it hands over to
def test_reference_names_the_steps_in_call_order(reference_text: str) -> None:
    _assert_in_order(
        reference_text,
        [
            "gap_sweep.py prompt",
            "correctness-review",
            "gap_sweep.py fold",
            "refute-pass.md",
        ],
    )


# contract-pin: command: the dispatch and retry limits the dispatching model follows
@pytest.mark.parametrize(
    "literal",
    ["dispatched once per run", "at most one retry", "at most two dispatches per run"],
)
def test_reference_states_the_dispatch_limits(
    reference_text: str, literal: str
) -> None:
    assert literal in reference_text


# contract-pin: path: the files the reference saves and the later steps read
@pytest.mark.parametrize(
    "name", ["focus-prompt.txt", "gap-sweep.txt", "gap-sweep-skipped.txt"]
)
def test_reference_names_the_files_it_saves(reference_text: str, name: str) -> None:
    assert name in reference_text


# contract-pin: command: every flag in the reference's gap_sweep.py commands is one the script lists in --help
def test_reference_commands_use_only_flags_the_script_defines(
    reference_text: str,
) -> None:
    commands = [
        call
        for call in documented_invocations(reference_text.splitlines())
        if call.script == SCRIPT_UNDER_PLUGIN and call.subcommand
    ]
    assert {call.subcommand for call in commands} == {"prompt", "fold"}
    for call in commands:
        assert "--aggregate" in call.flags, f"{call.subcommand} passes no --aggregate"
        assert_flags_listed(call.script, call.subcommand, call.flags)
    fold_flags = {
        flag for call in commands if call.subcommand == "fold" for flag in call.flags
    }
    assert "--reply" in fold_flags
    prompt_flags = {
        flag for call in commands if call.subcommand == "prompt" for flag in call.flags
    }
    assert "--focus-prompt" in prompt_flags


# ---------------------------------------------------------------- output format


def _bullet(text: str, field: str) -> str:
    """The `- `field` (only under `--deep`)` bullet, to the next bullet or
    blank line."""
    match = re.search(
        rf"^- `{field}` \(only under `--deep`\).*?(?=^- |\n\n|\Z)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    assert match is not None, f"output-format.md must document {field} as deep-only"
    return match.group(0)


# contract-pin: schema-field: gapSweep and source exist only under --deep, and gapSweep states the count limit
def test_output_format_documents_gap_sweep_fields_as_deep_only(
    output_format_text: str, gap_sweep
) -> None:
    gap_bullet = _bullet(output_format_text, "gapSweep")
    assert f"at most {gap_sweep.MAX_SWEEP_FINDINGS}" in gap_bullet
    assert gap_sweep.SWEEP_SOURCE in _bullet(output_format_text, "source")


# contract-pin: schema-field: the three summary sentences `fold` appends, as the gapSweep bullet shows them
def test_output_format_shows_the_gap_sweep_summary_sentences(
    output_format_text: str, gap_sweep
) -> None:
    bullet = " ".join(_bullet(output_format_text, "gapSweep").split())
    assert gap_sweep.found_sentence("<k>") in bullet
    assert gap_sweep.EMPTY_SENTENCE in bullet
    assert gap_sweep.failed_sentence("<reason>") in bullet


def _paragraph_before_heading(text: str, heading: str) -> str:
    """The paragraph that introduces `heading`'s fenced template: the last
    blank-line-separated paragraph before the fence that holds the heading."""
    heading_at = text.index(f"\n{heading}\n")
    fence_at = text.rindex("```", 0, heading_at)
    return text[:fence_at].rstrip().rsplit("\n\n", 1)[-1]


SWEEP_SENTENCES = (
    "Gap sweep: <k> new findings.",
    "Gap sweep: no new findings.",
    "Gap sweep failed: <reason>; the panel result stands.",
    "Gap sweep skipped: <reason>; the panel result stands.",
)


# contract-pin: schema-field: Step 7 appends the sentence for every gapSweep status to the final summary
def test_skill_step_7_appends_a_sweep_sentence_for_every_status(
    skill_text: str,
) -> None:
    step = " ".join(_skill_step(skill_text, r"7\. Generate report").split())
    assert "append the matching sentence to the final `summary`" in step
    for sentence in SWEEP_SENTENCES:
        assert sentence in step, f"step 7 must name {sentence!r}"


# contract-pin: schema-field: output-format lists the summary sentence for every gapSweep status
def test_output_format_lists_a_summary_sentence_for_every_status(
    output_format_text: str,
) -> None:
    flat = " ".join(_bullet(output_format_text, "gapSweep").split())
    for sentence in SWEEP_SENTENCES:
        assert sentence in flat, f"gapSweep bullet must name {sentence!r}"


# contract-pin: anchor: the ## Gap sweep heading in the prose template, described as deep-only
def test_output_format_prose_template_has_the_gap_sweep_section(
    output_format_text: str,
) -> None:
    assert re.search(r"^## Gap sweep$", output_format_text, re.MULTILINE)
    lead = _paragraph_before_heading(output_format_text, "## Gap sweep")
    assert "only under `--deep`" in lead


# contract-pin: schema-field: the skipped status and sentence step 7 writes when the sweep did not run
def test_output_format_documents_the_skipped_gap_sweep(
    output_format_text: str,
) -> None:
    flat = " ".join(_bullet(output_format_text, "gapSweep").split())
    assert 'status: "skipped"' in flat
    assert "Gap sweep skipped: <reason>; the panel result stands." in flat


# ---------------------------------------------------------------- process doc


# contract-pin: command: the Invocation section names the gap sweep
def test_process_doc_invocation_names_the_gap_sweep() -> None:
    text = PROCESS_DOC.read_text(encoding="utf-8")
    invocation = section(text, r"^## Invocation", boundary_pattern=r"^## ")
    assert "gap sweep" in invocation.lower()
