"""The skill wires the branch update in before staging and handles every result.

Structural only: the model-run paths have no deterministic test. These checks
tie the skill's step order, flag mapping and result table to the script's own
vocabulary, so a new result or flag cannot ship without a handler.
"""

from __future__ import annotations

import ast
import re
from collections import Counter
from collections.abc import Iterator

import pytest
from skill_doc_helpers import PLUGIN_ROOT, frontmatter
from sync_base_helpers import SCRIPTS_DIR, clean_branch, decide, sync_base

SKILL_DIR = PLUGIN_ROOT / "skills" / "code-review"
SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
BASE_SYNC = (SKILL_DIR / "base-sync.md").read_text(encoding="utf-8")

UPDATE_HEADING = re.compile(r"^### 1a\. Bring the branch up to date$", re.MULTILINE)
TARGETS_HEADING = re.compile(r"^### 1\. Determine target files$", re.MULTILINE)
UNDO_LINE = (
    "Undo (before review commits; discards later commits): git reset --hard <pre_sha>"
)
NO_UNDO = "none"
RESULTS_WITH_UNDO_LINE = {"rebased", "merged"}
CONTINUES = {"skip", "up-to-date", "rebased", "merged", "finished"}
# Results that hand the next step to a section of base-sync.md.
ROUTED = {"conflict", "unresolved", "rebased", "merged"}
PROCEDURE_ORDER = ("Resolve conflicts", "Clean update", "Verify", "Abort")
RESULT_TYPES = {"Decision", "SyncResult"}
PROGRESS_LINES = (
    "Fetching origin...",
    "Updating the branch...",
    "Resolving <N> conflicted file(s)...",
    "Verifying: <test/lint command>...",
)
EXPECTED_SKIP_REASONS = {
    "--background": "background",
    "--json": "json",
    "--internal": "internal",
    "--path": "path",
    "--all": "all",
}
# Skill flags that never skip the update by being present. `--since` skips only
# by the ref it names, which the script decides.
NON_SKIP_FLAGS = {
    "--agent",
    "--since",
    "--slice",
    "--resume",
    "--no-slice",
    "--expand",
    "--pdf",
    "--init-risks",
    "--force",
    "--reason",
    "--static-analysis",
    "--no-static-analysis",
}


def _literals(node: ast.expr) -> set[str]:
    """String constants an expression can evaluate to: itself, or either branch
    of a conditional."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _literals(node.body) | _literals(node.orelse)
    return set()


def _result_arguments(tree: ast.Module) -> Iterator[ast.expr]:
    """The first argument of each ``Decision``/``SyncResult`` call."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) in RESULT_TYPES
            and node.args
        ):
            yield node.args[0]


def _outcome_values(tree: ast.Module) -> Iterator[ast.expr]:
    """The values of the ``OUTCOME`` mapping."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and any(getattr(t, "id", None) == "OUTCOME" for t in node.targets)
            and isinstance(node.value, ast.Dict)
        ):
            yield from node.value.values


def _result_vocabulary() -> set[str]:
    """Every action a sync_base subcommand can print: the literal first argument
    of each result call, plus the update outcomes."""
    trees = [
        ast.parse(path.read_text(encoding="utf-8"))
        for path in SCRIPTS_DIR.glob("sync_base*.py")
    ]
    return {
        literal
        for tree in trees
        for expression in (*_result_arguments(tree), *_outcome_values(tree))
        for literal in _literals(expression)
    }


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
    assert not set(flags) & NON_SKIP_FLAGS
    assert skill_flags == set(flags) | NON_SKIP_FLAGS
    for reason in flags.values():
        decision = decide(clean_branch(), reason, None)
        assert (decision.action, decision.reason) == ("skip", reason)


def test_undo_line_is_printed_only_for_updates_that_changed_the_branch():
    undo = {result: row["undo"] for result, row in _results_table().items()}
    assert {
        result for result, cell in undo.items() if cell != NO_UNDO
    } == RESULTS_WITH_UNDO_LINE
    assert {undo[result] for result in RESULTS_WITH_UNDO_LINE} == {UNDO_LINE}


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
    assert stops == set(table) - CONTINUES - ROUTED - {"stop-dirty"}


def _section(heading: str) -> str:
    """Body of the ``## heading`` section of base-sync.md."""
    _, found, after = BASE_SYNC.partition(f"\n## {heading}\n")
    assert found, f"missing section: {heading}"
    return re.split(r"^## ", after, maxsplit=1, flags=re.MULTILINE)[0]


def _subcommands(text: str) -> list[str]:
    """``sync_base.py`` subcommands run in the fenced commands of ``text``, in order."""
    return re.findall(r'sync_base\.py" ([a-z-]+)', text)


def _gate_link() -> str:
    link = re.search(r"\[[^\]]*\]\((\.\./pr/SKILL\.md)#([^)]+)\)", _section("Verify"))
    assert link is not None, "Verify must link to the /pr quality gate"
    return link.group(0)


def test_each_result_row_names_a_next_action():
    headings = set(re.findall(r"^## (.+)$", BASE_SYNC, re.MULTILINE))
    for result, row in _results_table().items():
        routed = [name for name in headings if f"Go to {name}" in row["next"]]
        stops_or_continues = "STOP" in row["next"] or "step 1" in row["next"]
        assert stops_or_continues or routed, result
    assert {
        r for r, row in _results_table().items() if "Go to" in row["next"]
    } == ROUTED


def test_conflict_procedure_runs_continue_then_verification_then_finish():
    assert _subcommands(_section("Resolve conflicts")) == ["continue"]
    verify = _section("Verify")
    assert _subcommands(verify) == ["finish"]
    assert verify.index(_gate_link()) < verify.index('sync_base.py" finish')
    order = [BASE_SYNC.index(f"\n## {name}\n") for name in PROCEDURE_ORDER]
    assert order == sorted(order)


def test_finish_runs_after_verification_or_when_nothing_was_resolved():
    assert _subcommands(BASE_SYNC.partition("\n## Results\n")[0]) == ["start"]
    after_procedure = _subcommands(BASE_SYNC.partition("\n## Results\n")[2])
    assert after_procedure == ["continue", "finish", "finish", "abort"]
    assert _subcommands(_section("Clean update")) == ["finish"]


def test_verification_uses_the_pr_gate_detection_instead_of_copying_it():
    verify = _section("Verify")
    link = _gate_link()
    target, anchor = re.search(r"\((\.\./pr/SKILL\.md)#([^)]+)\)", link).groups()
    pr_skill = (SKILL_DIR / target).read_text(encoding="utf-8")
    slugs = {
        re.sub(r"[^a-z0-9 -]", "", heading.lower()).replace(" ", "-")
        for heading in re.findall(r"^#+ (.+)$", pr_skill, re.MULTILINE)
    }
    assert anchor in slugs
    assert not re.search(r"\b(pytest|npm test|go test|cargo test|mvn test)\b", verify)


def test_failed_verification_and_judgment_calls_abort_without_dispatching_agents():
    verify, resolve, abort_section = (
        _section(name) for name in ("Verify", "Resolve conflicts", "Abort")
    )
    assert _subcommands(abort_section) == ["abort"]
    assert re.search(r"non-zero exit.*go to Abort", verify, re.DOTALL)
    assert "go to Abort" in resolve
    assert abort_section.rstrip().splitlines()[-1].count("STOP") == 1
    conflict_procedure = BASE_SYNC.partition("\n## Resolve conflicts\n")[2]
    dispatching = [
        line
        for line in conflict_procedure.splitlines()
        if re.search(r"dispatch", line, re.IGNORECASE)
    ]
    assert dispatching
    assert all(re.search(r"\bno agent\b", line, re.IGNORECASE) for line in dispatching)


def test_resolved_files_are_reported_in_the_documented_format():
    assert "`<path>: <kept ours|kept theirs|combined> — <reason>`" in _section(
        "Resolve conflicts"
    )


def test_stale_state_line_tells_how_to_discard_the_record():
    stale = _results_table()["stale-state"]["line"]
    assert "sync_base.py finish" in stale
    assert "sync_base.py abort" not in stale.replace("`sync_base.py abort` refuses", "")


def test_skill_step_defers_conflict_handling_to_the_reference():
    update = UPDATE_HEADING.search(SKILL)
    targets = TARGETS_HEADING.search(SKILL)
    step = SKILL[update.end() : targets.start()]
    assert "(base-sync.md)" in step
    assert not set(re.findall(r"sync_base\.py (?:continue|finish|abort)", step))


def test_procedure_resolves_the_since_ref_before_the_review_lists_files():
    assert "resolve-since --since" in _section("Procedure")


def test_every_subcommand_the_skill_names_exists():
    named = {
        name
        for text in (SKILL, BASE_SYNC)
        for name in re.findall(r'sync_base\.py"? ([a-z][a-z-]*)', text)
    }
    assert {"start", "resolve-since", "continue", "finish", "abort"} <= named
    assert named <= set(sync_base.COMMANDS)


@pytest.mark.parametrize("line", PROGRESS_LINES)
def test_each_phase_has_its_own_progress_line(line):
    assert line in BASE_SYNC


def test_staging_a_resolved_conflict_is_an_allowed_tool():
    assert "`git add <path>`" in _section("Resolve conflicts")
    assert "Bash(git add *)" in frontmatter(SKILL)


def test_an_error_without_a_git_exit_code_has_its_own_wording():
    row = _results_table()["error"]
    assert "`exit_code` is null" in row["next"]
    assert "Cannot update: <error>." in row["next"]
