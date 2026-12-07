"""The skill wires the branch update in before staging and handles every result.

Structural only: the model-run paths have no deterministic test. These checks
tie the skill's step order, flag mapping and result table to the script's own
vocabulary, so a new result or flag cannot ship without a handler.
"""

from __future__ import annotations

import ast
import re
from collections import Counter

from skill_doc_helpers import PLUGIN_ROOT
from sync_base_helpers import SCRIPTS_DIR, clean_branch, decide

SKILL_DIR = PLUGIN_ROOT / "skills" / "code-review"
SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
BASE_SYNC = (SKILL_DIR / "base-sync.md").read_text(encoding="utf-8")

UPDATE_HEADING = re.compile(r"^### 1a\. Bring the branch up to date$", re.MULTILINE)
TARGETS_HEADING = re.compile(r"^### 1\. Determine target files$", re.MULTILINE)
UNDO_LINE = (
    "Undo (before review commits; discards later commits): git reset --hard <pre_sha>"
)
NO_UNDO = "none"
UNDONE_RESULTS = {"rebased", "merged"}
CONTINUES = {"skip", "up-to-date", "rebased", "merged"}
# `decide` returns these; `start` runs them and prints `rebased` or `merged`.
NEVER_PRINTED = {"rebase", "merge"}
EXPECTED_SKIP_REASONS = {
    "--background": "background",
    "--json": "json",
    "--internal": "internal",
    "--path": "path",
    "--all": "all",
}


def _literals(node: ast.expr) -> set[str]:
    """String constants an expression can evaluate to: itself, or either branch
    of a conditional."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _literals(node.body) | _literals(node.orelse)
    return set()


def _result_vocabulary() -> set[str]:
    """Every action a sync_base subcommand can print: the first argument of each
    ``Decision``/``SyncResult`` call, plus the update outcomes."""
    found: set[str] = set()
    for path in SCRIPTS_DIR.glob("sync_base*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", None) in {"Decision", "SyncResult"}
                and node.args
            ):
                found |= _literals(node.args[0])
            if (
                isinstance(node, ast.Assign)
                and any(getattr(t, "id", None) == "OUTCOME" for t in node.targets)
                and isinstance(node.value, ast.Dict)
            ):
                for value in node.value.values:
                    found |= _literals(value)
    return found - NEVER_PRINTED


def _table_rows(text: str, heading: str) -> list[list[str]]:
    """Cells of each data row of the first table under ``heading``."""
    _, _, after = text.partition(f"\n{heading}\n")
    rows: list[list[str]] = []
    for line in after.splitlines():
        if line.startswith("#") and rows:
            break
        if not line.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not set("".join(cells)) <= set("-: "):
            rows.append(cells)
    return rows[1:]


def _unquote(cell: str) -> str:
    return cell.strip("`")


def _results_table() -> dict[str, dict[str, str]]:
    rows = _table_rows(BASE_SYNC, "## Results")
    return {
        _unquote(row[0]): {"line": row[1], "next": row[2], "undo": _unquote(row[3])}
        for row in rows
    }


def test_update_step_precedes_target_files_and_staging():
    update = UPDATE_HEADING.search(SKILL)
    targets = TARGETS_HEADING.search(SKILL)
    assert update is not None and targets is not None
    assert update.start() < targets.start()
    assert "sync_base.py" in SKILL[update.end() : targets.start()]


def test_every_result_has_exactly_one_handler_row():
    handlers = Counter(_unquote(row[0]) for row in _table_rows(BASE_SYNC, "## Results"))
    assert handlers == Counter(dict.fromkeys(_result_vocabulary(), 1))


def test_each_flag_maps_to_the_skip_reason_the_script_skips_on():
    flags = {
        _unquote(row[0]).split()[0]: _unquote(row[1])
        for row in _table_rows(BASE_SYNC, "## Flags")
    }
    assert flags == EXPECTED_SKIP_REASONS
    skill_flags = {
        match
        for row in _table_rows(SKILL, "## Parse Arguments")
        for match in re.findall(r"--[a-z-]+", row[0])
    }
    assert set(flags) <= skill_flags
    for reason in flags.values():
        decision = decide(clean_branch(), reason, None)
        assert (decision.action, decision.reason) == ("skip", reason)


def test_undo_line_is_printed_only_for_updates_that_changed_the_branch():
    undo = {result: row["undo"] for result, row in _results_table().items()}
    assert {
        result for result, cell in undo.items() if cell != NO_UNDO
    } == UNDONE_RESULTS
    assert {undo[result] for result in UNDONE_RESULTS} == {UNDO_LINE}


def test_git_stash_appears_only_in_a_prohibition():
    stash_lines = [
        line
        for text in (SKILL, BASE_SYNC)
        for line in text.splitlines()
        if "git stash" in line
    ]
    unprohibited = [
        line
        for line in stash_lines
        if not re.search(r"\b(never|do not)\b", line, re.IGNORECASE)
    ]
    assert unprohibited == []


def test_report_lines_show_no_internal_result_token():
    vocabulary = _result_vocabulary()
    shown = []
    for result, row in _results_table().items():
        for token in vocabulary:
            quoted = re.search(rf"[`\"']{re.escape(token)}[`\"']", row["line"])
            hyphenated = "-" in token and re.search(rf"\b{token}\b", row["line"])
            if quoted or hyphenated:
                shown.append((result, token))
    assert shown == []


def test_only_successful_results_let_the_review_continue():
    table = _results_table()
    stops = {result for result, row in table.items() if "STOP" in row["next"]}
    assert stops == set(table) - CONTINUES - {"stop-dirty"}
