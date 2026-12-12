"""Code-defect mutations and seed profiles for test-smell-review.

A test smell is planted in the seed's test file by one text replacement, found by
a site finder as in `tests_family`: a pure function of one Python file that lists
every place the kind applies, in source order. The kinds, each tied to a smell
the lens contract names:

- `assertion-roulette`: the messages of three or more adjacent assertions removed.
- `eager-test`: a test merged into the one before it, so one test checks two behaviors.
- `conditional-test-logic`: an assertion wrapped in an `if`.
- `unseeded-rng`: the seed of a random generator dropped, so the test is erratic.
- `real-sleep`: a real `time.sleep` added to a unit test.
- `stub-call-check`: a check that a stub was called, on a test that asserts state.
- `mystery-guest`: an inline text literal replaced by a read of an external file.

`add-docstring`, plus the core `rename`, plant nothing and derive a clean fixture.
`SEED_SPECS` lists the clean seeds in `evals/fixtures`; each is registered as a
profile when its directory exists.
"""

from __future__ import annotations

import ast
from dataclasses import replace
from itertools import pairwise

from ..core import (
    RenameIdentifier,
    SeedProfile,
    Target,
    load_tree,
    register_seed,
)
from ._edit import require_fixtures_dir
from .tests_family import (
    ADD_DOCSTRING,
    FINDINGS_FIELD,
    Change,
    Kind,
    SeedSpec,
    Source,
    declare,
    targets_for,
)

TEST_SMELL = "test-smell-review"

_CONTRACT = "plugins/dev-team/agents/test-smell-review.md"
SLEEP_SECONDS = 2
EXTERNAL_DIR = "/srv/shared/fixtures"
# A finding names its smell in `smell` and again in `message`; either may carry the keyword.
SMELL_TEXT_FIELDS = ["smell", "message", "suggestedFix"]


def _line_start(source: Source, line: int) -> int:
    return source.index.offset(line, 0)


def _indent(stmt: ast.stmt) -> str:
    return " " * stmt.col_offset


def _own_asserts(fn: ast.FunctionDef) -> list[ast.Assert]:
    return [stmt for stmt in fn.body if isinstance(stmt, ast.Assert)]


def _uses_raises(fn: ast.FunctionDef) -> bool:
    return any(
        isinstance(node, ast.Attribute) and node.attr == "raises"
        for node in ast.walk(fn)
    )


# --- Assertion Roulette ---------------------------------------------------------


def _runs_of_adjacent(asserts: list[ast.Assert]) -> list[list[ast.Assert]]:
    runs: list[list[ast.Assert]] = []
    for stmt in asserts:
        if runs and runs[-1][-1].end_lineno + 1 == stmt.lineno:
            runs[-1].append(stmt)
        else:
            runs.append([stmt])
    return runs


MIN_ROULETTE_RUN = 3


def find_assertion_roulette(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.tests():
        for run in _runs_of_adjacent(_own_asserts(fn)):
            if len(run) < MIN_ROULETTE_RUN or not all(s.msg for s in run):
                continue
            blocked = None
            if any(s.lineno != s.end_lineno for s in run):
                blocked = "an assertion spans several lines"
            first, last = run[0], run[-1]
            start, end = source.lines(first.lineno, last.end_lineno)
            new = "".join(f"{_indent(s)}assert {source.segment(s.test)}\n" for s in run)
            summary = (
                f"the messages of the {len(run)} assertions of {fn.name} at lines "
                f"{first.lineno} to {last.end_lineno} removed, so a failure cannot be "
                "told apart"
            )
            changes.append(
                Change(first.lineno, start, end, new, summary, blocked, (fn.name,))
            )
    return changes


# --- Eager Test -------------------------------------------------------------------


def _merge_blocker(fn: ast.FunctionDef) -> str | None:
    if fn.args.args or fn.decorator_list:
        return "the test takes a fixture or has a decorator"
    if _is_docstring_first(fn):
        return "the test has a docstring"
    return None


def _is_docstring_first(fn: ast.FunctionDef) -> bool:
    first = fn.body[0]
    return (
        isinstance(first, ast.Expr)
        and isinstance(first.value, ast.Constant)
        and isinstance(first.value.value, str)
    )


def find_eager_test(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    tests = source.tests()
    changes = []
    for earlier, later in pairwise(tests):
        lines = source.index.lines
        gap = lines[earlier.end_lineno : later.lineno - 1]
        blocked = _merge_blocker(earlier) or _merge_blocker(later)
        if blocked is None and any(text.strip() for text in gap):
            blocked = "something sits between the two tests"
        first_body = later.body[0].lineno
        start = _line_start(source, earlier.end_lineno + 1)
        end = _line_start(source, first_body)
        summary = (
            f"the test {later.name} merged into {earlier.name}, so one test checks "
            "two behaviors"
        )
        changes.append(
            Change(
                earlier.end_lineno + 1,
                start,
                end,
                "",
                summary,
                blocked,
                (earlier.name, later.name),
                places=((path, earlier.lineno), (path, later.lineno)),
            )
        )
    return changes


# --- Conditional Test Logic -------------------------------------------------------


def _is_plain_reference(node: ast.expr) -> bool:
    """A name or attribute chain, which a guard can read without side effects."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return isinstance(node, ast.Name)


def find_conditional_logic(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.tests():
        for stmt in _own_asserts(fn):
            test = stmt.test
            if not (
                isinstance(test, ast.Compare)
                and _is_plain_reference(test.left)
                and stmt.lineno == stmt.end_lineno
            ):
                continue
            if any(
                isinstance(c, ast.Constant) and c.value is None
                for c in test.comparators
            ):
                continue
            guard = source.segment(test.left)
            indent = _indent(stmt)
            start, end = source.lines(stmt.lineno, stmt.end_lineno)
            body = source.text[start:end].rstrip("\n")
            new = f"{indent}if {guard} is not None:\n    {body}\n"
            summary = (
                f"the assertion of {fn.name} at line {stmt.lineno} wrapped in "
                f"`if {guard} is not None`, so it runs only on some inputs"
            )
            changes.append(
                Change(stmt.lineno, start, end, new, summary, None, (fn.name,))
            )
    return changes


# --- Erratic Test: an unseeded generator --------------------------------------------


def _is_seeded_rng(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "Random"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "random"
        and len(node.args) == 1
        and not node.keywords
    )


def _callers(source: Source, helper: str) -> list[ast.FunctionDef]:
    return [
        fn
        for fn in source.tests()
        if any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == helper
            for node in ast.walk(fn)
        )
    ]


def find_unseeded_rng(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.functions():
        for node in ast.walk(fn):
            if not _is_seeded_rng(node):
                continue
            callers = _callers(source, fn.name) or [fn]
            start, end = source.span(node.args[0])
            summary = (
                f"the seed of the random generator in {fn.name} dropped, so "
                f"{', '.join(c.name for c in callers)} gets different data on every run"
            )
            changes.append(
                Change(
                    node.lineno,
                    start,
                    end,
                    "",
                    summary,
                    None,
                    (fn.name, *(c.name for c in callers)),
                    places=tuple((path, c.lineno) for c in callers),
                )
            )
    return changes


# --- Slow Tests: a real sleep -------------------------------------------------------


def _imports_time(source: Source) -> bool:
    if source.tree is None:
        return False
    return any(
        isinstance(node, ast.Import) and any(a.name == "time" for a in node.names)
        for node in source.tree.body
    )


def find_real_sleep(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    if not _imports_time(source):
        return []
    changes = []
    for fn in source.tests():
        asserts = _own_asserts(fn)
        if not asserts or _uses_raises(fn):
            continue
        first = asserts[0]
        at = _line_start(source, first.lineno)
        new = f"{_indent(first)}time.sleep({SLEEP_SECONDS})\n"
        summary = (
            f"a real time.sleep({SLEEP_SECONDS}) added to {fn.name} before its "
            "assertion"
        )
        changes.append(Change(first.lineno, at, at, new, summary, None, (fn.name,)))
    return changes


# --- Overspecified Software: checking that a stub was called ---------------------------


def _dotted_name(node: ast.expr) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        return ".".join([node.id, *reversed(parts)])
    return None


def _stub_subjects(fn: ast.FunctionDef) -> list[str]:
    """The stubs a test configures: `x.m.return_value = v` or `x = Mock(return_value=v)`."""
    subjects = []
    for stmt in fn.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if isinstance(target, ast.Attribute) and target.attr == "return_value":
            name = _dotted_name(target.value)
            if name:
                subjects.append(name)
        elif (
            isinstance(target, ast.Name)
            and isinstance(stmt.value, ast.Call)
            and any(k.arg == "return_value" for k in stmt.value.keywords)
        ):
            subjects.append(target.id)
    return subjects


def find_stub_call_check(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.tests():
        for subject in _stub_subjects(fn):
            body = ast.get_source_segment(source.text, fn) or ""
            blocked = (
                "the test already verifies calls on the stub"
                if f"{subject}.assert" in body or f"{subject}.call" in body
                else None
            )
            at = _line_start(source, fn.end_lineno + 1)
            last = fn.body[-1]
            new = f"{_indent(last)}{subject}.assert_called()\n"
            summary = (
                f"a check that the stub {subject} was called added to the end of "
                f"{fn.name}, which already asserts the outcome"
            )
            changes.append(
                Change(
                    fn.end_lineno + 1, at, at, new, summary, blocked, (fn.name, subject)
                )
            )
    return changes


# --- Mystery Guest ---------------------------------------------------------------------

MIN_LITERAL_LENGTH = 8


def find_mystery_guest(path: str, files: dict[str, str]) -> list[Change]:
    source = Source.read(path, files)
    changes = []
    for fn in source.tests():
        for stmt in fn.body:
            value = getattr(stmt, "value", None)
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and isinstance(value, ast.Constant)
                and isinstance(value.value, str)
                and len(value.value) >= MIN_LITERAL_LENGTH
            ):
                continue
            start, end = source.span(value)
            new = f'Path("{EXTERNAL_DIR}/{fn.name}.txt").read_text()'
            summary = (
                f"the text `{stmt.targets[0].id}` of {fn.name} at line {stmt.lineno} "
                "read from a file the test does not create"
            )
            changes.append(
                Change(stmt.lineno, start, end, new, summary, None, (fn.name,))
            )
    return changes


# --- the kinds ---------------------------------------------------------------------------


def _provenance(smell: str) -> str:
    return f"Contract: {_CONTRACT} § Detect ({smell})."


ASSERTION_ROULETTE = declare(
    Kind(
        "assertion-roulette",
        "assertion block",
        find_assertion_roulette,
        (
            "assertion roulette",
            "bare assertion",
            "without a message",
            "without message",
            "no message",
            "no assertion message",
            "assertion message",
            "cannot be localized",
            "can't be localized",
            "which assertion",
        ),
        ("warning", "suggestion"),
        _provenance("Code smells: Assertion Roulette"),
    )
)
EAGER_TEST = declare(
    Kind(
        "eager-test",
        "test pair",
        find_eager_test,
        (
            "eager test",
            "multiple behaviors",
            "multiple behaviours",
            "more than one behavior",
            "more than one behaviour",
            "two behaviors",
            "two behaviours",
            "several behaviors",
            "split test",
            "does too much",
        ),
        ("warning", "suggestion"),
        _provenance("Code smells: Obscure Test, sub-type Eager Test"),
    )
)
CONDITIONAL_LOGIC = declare(
    Kind(
        "conditional-test-logic",
        "assertion",
        find_conditional_logic,
        (
            "conditional test logic",
            "conditional logic",
            "if statement",
            "conditionally",
            "guarded assertion",
            "may not run",
            "may be skipped",
            "branch in the test",
        ),
        ("error", "warning"),
        _provenance("Code smells: Conditional Test Logic"),
    )
)
UNSEEDED_RNG = declare(
    Kind(
        "unseeded-rng",
        "seeded generator",
        find_unseeded_rng,
        (
            "erratic",
            "flaky",
            "non-determin",
            "nondetermin",
            "unseeded",
            "not seeded",
            "no seed",
            "different on every run",
            "differs on every run",
        ),
        ("error", "warning"),
        _provenance("Behavior smells: Erratic Test, random values"),
    )
)
REAL_SLEEP = declare(
    Kind(
        "real-sleep",
        "test",
        find_real_sleep,
        (
            "sleep",
            "slow test",
            "slow tests",
            "real time",
            "wall-clock",
            "wall clock",
            "nondeterministic timing",
            "real delay",
        ),
        ("error", "warning"),
        _provenance("Behavior smells: Slow Tests and Erratic Test, real timers"),
    )
)
STUB_CALL_CHECK = declare(
    Kind(
        "stub-call-check",
        "stub",
        find_stub_call_check,
        (
            "overspecified",
            "over-specified",
            "assert_called",
            "interaction",
            "behavior verification",
            "behaviour verification",
            "implementation detail",
            "call check",
            "stub was called",
        ),
        ("warning", "suggestion"),
        _provenance(
            "Test double misuse: Overspecified Software, a Mock where a Stub would do"
        ),
    )
)
MYSTERY_GUEST = declare(
    Kind(
        "mystery-guest",
        "text literal",
        find_mystery_guest,
        (
            "mystery guest",
            "external file",
            "external data",
            "fixture file",
            "file the test does not create",
            "outside the test",
            "read_text",
        ),
        ("error", "warning"),
        _provenance("Code smells: Obscure Test, sub-type Mystery Guest"),
    )
)

SMELL_KINDS = (
    ASSERTION_ROULETTE,
    EAGER_TEST,
    CONDITIONAL_LOGIC,
    UNSEEDED_RNG,
    REAL_SLEEP,
    STUB_CALL_CHECK,
    MYSTERY_GUEST,
    ADD_DOCSTRING,
)

# --- seed profiles -------------------------------------------------------------------------

SEED_SPECS = (
    SeedSpec(
        "lv-ts-order-pricing",
        TEST_SMELL,
        "test_pricing.py",
        ("BULK_QUANTITY", "BULK_THRESHOLD_UNITS"),
    ),
    SeedSpec(
        "lv-ts-session-store",
        TEST_SMELL,
        "test_sessions.py",
        ("MAX_SESSIONS_PER_USER", "SESSION_CAP_PER_USER"),
    ),
    SeedSpec(
        "lv-ts-text-wrap",
        TEST_SMELL,
        "test_textwrap_lite.py",
        ("DEFAULT_WIDTH", "STANDARD_LINE_WIDTH"),
    ),
    SeedSpec(
        "lv-ts-config-loader",
        TEST_SMELL,
        "test_settings.py",
        ("MAX_RETRIES", "RETRY_CEILING"),
    ),
    SeedSpec(
        "lv-ts-notifier",
        TEST_SMELL,
        "test_notifier.py",
        ("MAX_SMS_LENGTH", "SMS_CHARACTER_LIMIT"),
    ),
    SeedSpec(
        "lv-ts-leaderboard",
        TEST_SMELL,
        "test_leaderboard.py",
        ("TOP_COUNT", "TOP_LIST_SIZE"),
    ),
    SeedSpec(
        "lv-ts-invoice-numbers",
        TEST_SMELL,
        "test_invoices.py",
        ("PAYMENT_TERM_DAYS", "NET_TERM_DAYS"),
    ),
    SeedSpec(
        "lv-ts-recipe-scaler",
        TEST_SMELL,
        "test_recipes.py",
        ("MAX_SERVINGS", "SERVINGS_CEILING"),
    ),
)


def _with_smell_text(target: Target) -> Target:
    """A planted finding may name its smell in `smell`, so that field is searched too."""
    if target.finding_id is None:
        return target
    return replace(target, match={**target.match, "textFields": SMELL_TEXT_FIELDS})


def profile_for(spec: SeedSpec, fixtures_dir) -> SeedProfile:
    files = load_tree(fixtures_dir / spec.stem)
    targets = {
        kind.name: tuple(
            _with_smell_text(target) for target in targets_for(kind, spec.path, files)
        )
        for kind in SMELL_KINDS
    }
    targets["rename"] = (
        Target(
            f"the constant {spec.rename[0]} renamed to {spec.rename[1]}, behavior unchanged",
            edits=(RenameIdentifier(*spec.rename),),
        ),
    )
    return SeedProfile(spec.stem, spec.lens, targets, verdicts=("pass", None))


for _spec in SEED_SPECS:
    if (require_fixtures_dir() / _spec.stem).is_dir():
        register_seed(profile_for(_spec, require_fixtures_dir()))

__all__ = ["FINDINGS_FIELD", "SEED_SPECS", "SMELL_KINDS", "TEST_SMELL", "profile_for"]
