"""The skill wires the branch update in before staging and handles every result.

Structural only: the model-run paths have no deterministic test. These checks
tie the skill's step order, flag mapping and result table to the script's own
vocabulary, so a new result or flag cannot ship without a handler.
"""

from __future__ import annotations

import ast
import dataclasses
import re
from collections import Counter
from collections.abc import Iterator

import pytest
from skill_doc_helpers import PLUGIN_ROOT, frontmatter_fields
from sync_base_helpers import (
    MERGE,
    OUTCOME,
    REBASE,
    SCRIPTS_DIR,
    SyncResult,
    clean_branch,
    decide,
    sync_base,
)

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
# Printed only by the ``decide`` subcommand, which the skill never runs; ``start``
# turns each into the outcome of the update it ran.
DECIDE_ONLY = {REBASE, MERGE}
# Names a result call may pass as its action, with the value each stands for.
ACTION_CONSTANTS = {"REBASE": REBASE, "MERGE": MERGE}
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
    "--deep",
    "--pdf",
    "--init-risks",
    "--force",
    "--reason",
    "--static-analysis",
    "--no-static-analysis",
}


def _literals(node: ast.expr) -> set[str]:
    """Actions an expression can evaluate to. Fails on a shape it cannot read, so
    a new way of building a result cannot drop out of the vocabulary unseen."""
    match node:
        case ast.Constant(value=str(value)):
            return {value}
        case ast.Name(id=name) if name in ACTION_CONSTANTS:
            return {ACTION_CONSTANTS[name]}
        case ast.IfExp(body=body, orelse=orelse):
            return _literals(body) | _literals(orelse)
        case ast.Subscript(value=ast.Name(id="OUTCOME")):
            return set(OUTCOME.values())
    raise AssertionError(f"unreadable result action: {ast.unparse(node)}")


def _result_arguments(tree: ast.Module) -> Iterator[ast.expr]:
    """The action argument of each ``Decision``/``SyncResult`` call. A call that
    only unpacks ``**fields`` passes an earlier result through and adds none."""
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) in RESULT_TYPES
        ):
            yield from node.args[:1]
            yield from (kw.value for kw in node.keywords if kw.arg == "action")


def _result_vocabulary() -> set[str]:
    """Every action a sync_base subcommand can print."""
    trees = [
        ast.parse(path.read_text(encoding="utf-8"))
        for path in SCRIPTS_DIR.glob("sync_base*.py")
    ]
    return {
        literal
        for tree in trees
        for expression in _result_arguments(tree)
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
    vocabulary = _result_vocabulary()
    assert vocabulary >= DECIDE_ONLY
    assert handlers == Counter(dict.fromkeys(vocabulary - DECIDE_ONLY, 1))


@pytest.mark.parametrize(
    ("source", "actions"),
    [
        ('Decision("skip")', {"skip"}),
        ("Decision(MERGE if published else REBASE)", {"merge", "rebase"}),
        ('SyncResult("finished" if done else "nothing-to-finish")', None),
        ("SyncResult(OUTCOME[kind])", {"rebased", "merged"}),
        ('SyncResult(action="error")', {"error"}),
        ("SyncResult(**fields)", set()),
    ],
)
def test_vocabulary_reads_every_known_way_of_naming_an_action(source, actions):
    expected = {"finished", "nothing-to-finish"} if actions is None else actions
    found = set()
    for expression in _result_arguments(ast.parse(source)):
        found |= _literals(expression)
    assert found == expected


@pytest.mark.parametrize(
    "source", ["Decision(chosen)", "SyncResult(pick())", 'Decision(f"{kind}d")']
)
def test_vocabulary_rejects_an_action_it_cannot_read(source):
    (expression,) = _result_arguments(ast.parse(source))
    with pytest.raises(AssertionError, match="unreadable result action"):
        _literals(expression)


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


def _code_spans(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def _named_subcommands(text: str) -> list[str]:
    """``sync_base.py`` subcommands ``text`` names, quoted script path or bare."""
    return re.findall(r'sync_base\.py"? ([a-z][a-z-]*)', text)


def test_resolved_file_lines_offer_exactly_the_three_documented_labels():
    (template,) = [
        span
        for span in _code_spans(_section("Resolve conflicts"))
        if span.startswith("<path>:")
    ]
    fields = re.fullmatch(r"<path>: <([^>]+)> — <reason>", template)
    assert fields is not None
    assert fields.group(1).split("|") == ["kept ours", "kept theirs", "combined"]


def test_stale_state_line_tells_to_run_finish_and_not_abort():
    line = _results_table()["stale-state"]["line"]
    assert re.findall(r"Run `sync_base\.py ([a-z-]+)`", line) == ["finish"]
    # The one other mention of abort is the sentence saying that it refuses.
    assert re.findall(r"sync_base\.py\"? ([a-z-]+)", line) == ["abort", "finish"]


def test_skill_step_defers_conflict_handling_to_the_reference():
    update = UPDATE_HEADING.search(SKILL)
    targets = TARGETS_HEADING.search(SKILL)
    step = SKILL[update.end() : targets.start()]
    assert re.findall(r"\]\(([^)]+)\)", step) == ["base-sync.md"]
    assert _named_subcommands(step) == ["start"]


@pytest.mark.parametrize(
    "command",
    ["sync_base.py abort", 'python3 "${CLAUDE_PLUGIN_ROOT}/x/sync_base.py" abort'],
    ids=["bare", "quoted-path"],
)
def test_subcommand_extractor_sees_both_ways_of_writing_a_command(command):
    assert _named_subcommands(command) == ["abort"]


def test_procedure_resolves_the_since_ref_before_the_review_lists_files():
    assert _named_subcommands(_section("Procedure")) == ["start", "resolve-since"]


def test_every_subcommand_the_skill_names_exists():
    named = set(_named_subcommands(SKILL) + _named_subcommands(BASE_SYNC))
    assert {"start", "resolve-since", "continue", "finish", "abort"} <= named
    assert named <= set(sync_base.COMMANDS)


def test_every_git_command_that_resolves_a_conflict_is_an_allowed_tool():
    commands = {
        " ".join(span.split()[:2])
        for span in _code_spans(_section("Resolve conflicts"))
        if span.startswith("git ")
    }
    granted = frontmatter_fields(SKILL)["allowed-tools"]
    assert commands == {"git add"}
    assert all(f"Bash({command} *)" in granted for command in commands)


def test_an_error_without_a_git_exit_code_has_its_own_report_line():
    field, fallback = _code_spans(_results_table()["error"]["next"])
    assert field in {f.name for f in dataclasses.fields(SyncResult)}
    assert (field, fallback) == (
        "exit_code",
        "Cannot update: <error>. Fix the cause, then re-run.",
    )
