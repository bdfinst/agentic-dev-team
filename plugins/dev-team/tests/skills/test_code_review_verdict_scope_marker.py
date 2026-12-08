"""code-review/SKILL.md step 4's ledger-scoped dispatch agrees with the scripts
and ledger it names.

The skip/fail-closed/most-recent-wins behavior itself is proven by
`tests/scripts/test_verdict_scope.py`'s unit and CLI-round-trip tests. This
file checks that the documented `verdict_scope.py` call uses flags the script
lists, that the output keys and the skip outcome the doc names are what the
script emits and honors, that the ledger row shown in output-format.md has the
fields `review_verdicts` writes, and that the PR-gate hook the doc names exists.
Step 5's `ledgerSkipped` field is a marked pin.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

from skill_doc_helpers import PLUGIN_ROOT, assert_flags_listed, option_flags

from _repo_root import REPO_ROOT

_LIB_DIR = REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from review_verdicts import emit_review_verdict, hash_file

SKILL = REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "SKILL.md"
OUTPUT_FORMAT = (
    REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "output-format.md"
)

_STEP4_START = "### 4. Run each enabled agent"
_STEP4_END = "\n### 5. Aggregate results"
_STEP5_START = "### 5. Aggregate results"
_STEP5_END = "#### 5a. Apply ACCEPTED-RISKS.md"
_VERDICT_SCOPE_CALL = re.compile(
    r'python3 "\$CLAUDE_PLUGIN_ROOT/(scripts/verdict_scope\.py)"(.*)'
)
_SCRIPT_TIMEOUT_SECONDS = 60
_LENS = "correctness-review"
_FILE = "src/a.py"


def _skill_text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _section(text: str, start: str, end: str) -> str:
    assert start in text, f"marker not found: {start!r}"
    after_start = text.split(start, 1)[1]
    assert end in after_start, f"marker not found: {end!r}"
    return after_start.split(end, 1)[0]


def _step4_section() -> str:
    return _section(_skill_text(), _STEP4_START, _STEP4_END)


def _step5_section() -> str:
    return _section(_skill_text(), _STEP5_START, _STEP5_END)


def _documented_call() -> tuple[str, str]:
    ((script, args),) = _VERDICT_SCOPE_CALL.findall(_step4_section())
    return script, args


def _run_verdict_scope(root) -> dict:
    script, _ = _documented_call()
    proc = subprocess.run(
        [
            sys.executable,
            str(PLUGIN_ROOT / script),
            "--root",
            str(root),
            "--lens-files",
            json.dumps({_LENS: [_FILE]}),
        ],
        capture_output=True,
        text=True,
        timeout=_SCRIPT_TIMEOUT_SECONDS,
        check=True,
    )
    return json.loads(proc.stdout)


def _root_with_ledger_row(root, outcome: str):
    target = root / _FILE
    target.parent.mkdir(parents=True)
    target.write_text("print('x')\n", encoding="utf-8")
    emit_review_verdict(root, _LENS, _FILE, hash_file(target), outcome)
    return root


def test_step4_verdict_scope_call_uses_flags_the_script_lists() -> None:
    script, args = _documented_call()
    flags = option_flags(args)
    assert "--lens-files" in flags
    assert (PLUGIN_ROOT / script).is_file()
    assert_flags_listed(script, "", flags)


def test_step4_printed_output_shape_covers_every_key_the_script_emits(
    tmp_path,
) -> None:
    section = _step4_section()
    after_call = section[_VERDICT_SCOPE_CALL.search(section).end() :]
    printed = re.search(r"Prints `(\{.*\})`", after_call)
    assert printed, "step 4 documents no printed output shape"
    documented = set(re.findall(r'"(\w+)":', printed.group(1)))
    emitted = set(_run_verdict_scope(tmp_path))
    assert "fullySkippedLenses" in emitted
    assert emitted <= documented
    assert "fullySkippedLenses" in OUTPUT_FORMAT.read_text(encoding="utf-8")


def test_step4_names_the_ledger_outcome_the_script_skips_on_and_no_other(
    tmp_path,
) -> None:
    outcome = re.search(r'outcome: "(\w+)"', _step4_section())
    assert outcome, "step 4 names no ledger outcome"
    cleared = _run_verdict_scope(
        _root_with_ledger_row(tmp_path / "a", outcome.group(1))
    )
    other = "findings" if outcome.group(1) == "pass" else "pass"
    not_cleared = _run_verdict_scope(_root_with_ledger_row(tmp_path / "b", other))
    assert cleared["fullySkippedLenses"] == [_LENS]
    assert not_cleared["fullySkippedLenses"] == []
    assert not_cleared["toDispatch"] == {_LENS: [_FILE]}


def test_step4_pr_gate_hook_exists_and_reads_the_subject_hash_the_doc_names() -> None:
    step4 = _step4_section()
    assert "subject_hash" in step4
    hooks = re.findall(r"hooks/[\w/]+\.py", step4)
    assert "hooks/pre_pr_review.py" in hooks
    for hook in hooks:
        assert (PLUGIN_ROOT / hook).is_file(), f"missing {hook}"
    assert "subject_hash" in (PLUGIN_ROOT / "hooks" / "pre_pr_review.py").read_text(
        encoding="utf-8"
    )


# contract-pin: schema-field: ledgerSkipped array in the /code-review --json object that CI callers parse; it must not force overall, the field /pr's quality gate reads
def test_step5_folds_in_ledger_skips() -> None:
    section = _step5_section()
    assert "ledgerSkipped" in section
    assert (
        "does **not** force `overall`" in section
        or "does not force `overall`" in section
    )


def test_output_format_ledger_row_example_has_the_fields_review_verdicts_writes(
    tmp_path,
) -> None:
    text = OUTPUT_FORMAT.read_text(encoding="utf-8")
    block = text.split("## Aggregated JSON result", 1)[1].split("```json\n", 1)[1]
    example = json.loads(block.split("\n```", 1)[0])
    (entry,) = example["ledgerSkipped"]
    assert set(entry) == {"lens", "file", "verdict"}
    ledger = (
        _root_with_ledger_row(tmp_path, "pass")
        / ".claude"
        / "metrics"
        / "review-verdicts.jsonl"
    )
    (row,) = [json.loads(line) for line in ledger.read_text().splitlines()]
    assert set(entry["verdict"]) == set(row)
