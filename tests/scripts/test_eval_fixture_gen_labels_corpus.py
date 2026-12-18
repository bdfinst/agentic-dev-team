"""What every generated `lv-*` case claims, checked across the whole corpus.

A case measures whether a review lens catches one planted defect, so a label that
a report of something else satisfies, or a mutant that crashes instead of showing
the defect, corrupts the measurement. These checks read the committed fixtures
and expected entries.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from functools import cache
from pathlib import Path

from _repo_root import REPO_ROOT

for _path in (REPO_ROOT / "scripts", REPO_ROOT / "scripts" / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from eval_fixture_gen_lib.mutations_code._sites import undefined_names
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
# Words that carry none of the defect vocabulary of any lens.
UNRELATED = "Everything here reads well and carries on as expected."


def generated_cases() -> list[tuple[str, str, dict]]:
    """(stem, lens, block) of every generated `lv-*` case."""
    cases = []
    for path in sorted(EXPECTED.glob("lv-*.json")):
        entry = json.loads(path.read_text(encoding="utf-8"))
        for lens, block in entry["agents"].items():
            if block.get("_calibration", {}).get("source") == "generated":
                cases.append((path.stem, lens, block))
    return cases


CASES = generated_cases()
PLANTED = [
    (stem, lens, block, label)
    for stem, lens, block in CASES
    for label in block["expectedFindingIds"]
]


def python_files(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(directory.rglob("*.py"))
    }


def test_the_corpus_holds_generated_cases():
    assert len(PLANTED) > 500


def test_no_generated_case_reads_a_name_that_its_seed_does_not_define():
    problems = []
    for stem, _, block in CASES:
        seed = FIXTURES / block["_calibration"]["seed"]
        seed_files = python_files(seed)
        for name, text in python_files(FIXTURES / stem).items():
            fresh = undefined_names(text) - undefined_names(seed_files.get(name, ""))
            if fresh:
                problems.append(f"{stem}: {name} reads {sorted(fresh)}")

    assert problems == []


def test_every_planted_label_looks_for_its_keywords_in_the_finding_text_only():
    allowed = {"message", "suggestedFix", "category", "smell"}
    problems = [
        f"{stem}: {label['id']} searches {label.get('textFields')}"
        for stem, _, _, label in PLANTED
        if not {"message", "suggestedFix"} <= set(label.get("textFields", ()))
        or not set(label["textFields"]) <= allowed
    ]

    assert problems == []


def test_a_finding_of_the_right_severity_that_names_nothing_of_the_defect_matches_no_label():
    problems = []
    for stem, lens, _, label in PLANTED:
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        spec = grading_spec(lens, entry).spec
        finding = {
            "severity": label["severityAnyOf"][0],
            "file": f"{stem}/module.py",
            "category": "unrelated",
            "line": 1,
            "message": UNRELATED,
            "suggestedFix": UNRELATED,
        }

        failures = grade_finding_ids(spec, {"issues": [finding], "status": "warn"})

        if not any("no finding matches" in failure for failure in failures):
            problems.append(f"{stem}: {label['id']}")

    assert problems == []


# How a reviewer words each defect kind; every label must still accept it.
NATURAL_WORDING = {
    "drop-guard": "The validation that rejected bad input was removed, so invalid values pass through.",
    "drop-assignment": "The assignment was removed, so the value is stale when it is read later.",
    "fstring-to-literal": "The string lost its f prefix, so the braces are printed literally.",
    "invert-comparison": "The condition is inverted and takes the opposite branch.",
    "gt-to-ge": "Off-by-one at the boundary: `>=` now includes the equal value.",
    "ge-to-gt": "Off-by-one at the boundary: the comparison is now strict and drops the equal case.",
    "le-to-lt": "Off-by-one at the boundary: the comparison is now exclusive.",
    "lt-to-le": "Off-by-one at the boundary: `<=` now includes the equal value.",
    "drop-lock": "Without the lock, concurrent callers can race and lose updates to the counter.",
    "drop-await": "The call is no longer awaited, so the coroutine never runs.",
    "drop-join": "The thread is not joined, so the function returns while it is still running.",
    "swap-lock-order": "The locks are taken in the opposite order elsewhere, which can deadlock.",
    "drop-idempotency-guard": "Without the duplicate check a retried request is processed twice.",
    "drop-with-resource": "The file is opened without a with statement, so it is never closed.",
    "drop-timeout": "The request has no timeout and can hang forever.",
    "unbound-collection": "The queue lost its maxsize, so it can grow without bound.",
    "drop-evict-guard": "The eviction was removed, so the cache grows without limit.",
    "inline-hoisted-query": "The query now runs on every iteration of the loop, an N+1 pattern.",
    "magic-number": "86400 is a magic number; extract it to a named constant.",
    "noun-function-name": "This name is a noun, but a function name should start with a verb.",
    "generic-function-name": "This is a vague name that says nothing about what the function does.",
    "non-predicate-boolean": "A boolean should be named like a predicate, with an is_ or has_ prefix.",
    "opposite-name": "The name is misleading: it holds the opposite of what it says.",
    "abbreviated-name": "This abbreviation should be spelled out.",
    "nesting-depth": "The conditions are nested four levels deep; use guard clauses.",
    "duplicated-block": "This duplicates the logic of the helper instead of calling it.",
    "inline-construction": "The service builds its own collaborator and ignores the injected one.",
    "circular-import": "These two modules import each other, a circular import.",
    "entity-returned-from-adapter": "The adapter returns the domain entity instead of a DTO.",
    "rule-inlined-in-caller": "The business rule is reimplemented here instead of on the entity.",
    "state-set-directly": "The caller sets the state directly and bypasses the transition and its invariants.",
    "domain-imports-adapter": "The domain layer imports an adapter, which breaks the dependency rule.",
    "domain-imports-application": "The domain layer imports the application layer, against the dependency rule.",
    "application-imports-adapter": "The application layer imports a concrete adapter instead of using the port.",
    "domain-imports-infrastructure": "The domain module imports an infrastructure library.",
    "cross-context-import": "One bounded context imports another context directly.",
    "drop-assert": "This test has no assertions, so it can never fail.",
    "weaken-assert": "The assertion only checks `is not None`, so it is too weak to catch a wrong value.",
    "tautology": "The expected value is computed by the code under test, so the assertion compares the result to itself.",
    "drop-error-test": "The error path is not tested: nothing checks that invalid input raises.",
    "drop-edge-test": "The empty input edge case is no longer tested.",
    "broaden-raises": "`pytest.raises(Exception)` is too broad and accepts any exception.",
    "vague-test-name": "`test_case_3` is a vague name that does not describe the behavior.",
    "change-limit": "An acceptance criterion is not met: the limit is one more than the specification says.",
    "flip-boundary": "An acceptance criterion is not met: the boundary is now inclusive.",
    "drop-validation": "The requirement to reject blank input is no longer enforced.",
    "wrong-status": "An acceptance criterion is not met: the endpoint returns the wrong status code.",
    "delete-function": "The specification requires this function but it is not implemented.",
    "sec-sql-format": "User input is concatenated into the SQL query, which allows SQL injection.",
    "sec-shell-injection": "The command is built from user input and run through a shell.",
    "sec-authz-drop": "The ownership check was removed, so any user can read another user's note.",
    "sec-unsafe-yaml": "yaml.load on untrusted text allows arbitrary code execution.",
    "sec-timing-compare": "The secret is compared with ==, which leaks timing; use compare_digest.",
    "sec-hardcoded-credential": "The key is hardcoded in the source.",
    "sec-weak-hash": "MD5 is a broken hash for passwords.",
    "sec-weak-random": "The token comes from the random module, which is predictable.",
    "sec-jwt-verify-off": "The JWT is decoded with signature verification disabled.",
    "sec-unsafe-eval": "eval on user input allows code execution.",
    "sec-path-traversal": "The file name is not validated, which allows path traversal.",
    "sec-tls-verify-off": "The request disables TLS certificate verification.",
    "sec-log-secret": "The password is written to the log.",
    "sec-xss-unescaped": "User text is inserted into HTML without escaping, which allows XSS.",
    "sec-error-detail-leak": "The stack trace is returned to the caller.",
    "doc-wrong-return": "The docstring says it returns the amount but the code returns the discount.",
    "doc-wrong-raises": "The docstring documents KeyError but the code raises ValueError.",
    "doc-wrong-default": "The docstring says the argument defaults to 0 but the signature uses 1.",
    "doc-wrong-type": "The docstring gives the parameter type as str but it is annotated as float.",
    "doc-swapped-params": "The descriptions of the two parameters are swapped in the docstring.",
    "doc-wrong-summary": "The docstring summary describes a different function.",
    "doc-phantom-param": "The docstring documents a parameter that does not exist in the signature.",
    "doc-comment-drift": "The comment contradicts what the code does and is out of date.",
    "doc-tracker-id": "The comment carries a ticket reference.",
    "doc-readme-stale-call": "The README example calls a function that no longer exists.",
    "doc-readme-wrong-arg": "The README example passes an argument the function does not accept.",
    "doc-readme-removed-feature": "The README documents a function that does not exist.",
    "a11y-img-alt-drop": "The image has no alt attribute, so it has no text alternative.",
    "a11y-input-label-drop": "The input has no associated label, so it has no accessible name.",
    "a11y-name-drop": "The icon-only button has no accessible name for a screen reader.",
    "a11y-svg-name-drop": "The SVG icon has no accessible text.",
    "a11y-div-button": "A clickable div is used instead of a button, so it is not keyboard operable.",
    "a11y-semantic-div": "A div is used where a semantic landmark element fits.",
    "a11y-heading-skip": "The heading level skips from h2 to h5.",
    "a11y-role-redundant": "The role is redundant because the element already has it implicitly.",
    "a11y-aria-hidden-focusable": "aria-hidden is set on a focusable link, hiding it from a screen reader.",
    "a11y-live-drop": "The status region lost its aria-live, so updates are not announced.",
    "a11y-announce-drop": "The update is no longer announced to a screen reader through the live region.",
    "a11y-focus-insert-drop": "Focus is not moved to the inserted content, so keyboard users lose their place.",
    "a11y-contrast-low": "The text color has too low a contrast ratio against the background, under 4.5:1.",
    "a11y-outline-none": "The focus outline is removed, so there is no visible focus indicator for keyboard users.",
    "a11y-required-drop": "The required field no longer has the required or aria-required attribute.",
    "a11y-error-unassociated": "The error message is not associated with its field through aria-describedby.",
    "a11y-tabindex-drop": "The custom widget has no tabindex, so it is not focusable by keyboard.",
    "a11y-keyhandler-drop": "The widget has a click handler but no keyboard handler, so Enter and Space do nothing.",
    "a11y-modal-nontrapping": "The dialog is opened with show, not showModal, so focus is not trapped.",
    "a11y-focus-not-returned": "Focus is not returned to the control that opened the dialog when it closes.",
    "a11y-trap-no-escape": "The focus trap has no Escape key, so keyboard users cannot leave it.",
    "ang-computed-side-effect": "This computed has a side effect, so it is no longer pure.",
    "ang-effect-self-write": "The effect writes a signal it also reads, which can loop forever.",
    "ang-expression-changed": "The value changes after it has been checked, which raises ExpressionChangedAfterItHasBeenChecked.",
    "ang-missing-unsubscribe": "The subscription is never unsubscribed in ngOnDestroy, so it leaks.",
    "ang-nested-subscribe": "This subscribe callback is nested inside another; use switchMap.",
    "ang-onpush-mutation": "The OnPush component mutates the object in place, so the change is not detected.",
    "ang-signal-mutated-in-place": "The signal's value is mutated in place, so subscribers are not notified; set a new object.",
    "ang-signal-read-outside": "The signal is read outside a reactive context, so the result is a stale snapshot.",
    "ang-subscription-leak": "The subscription has no takeUntil or unsubscribe, so it leaks after destroy.",
    "ang-zone-not-reentered": "The callback runs outside the zone and never re-enters it, so change detection does not run.",
    "assertion-roulette": "The test has several bare assertions without a message, so a failure is hard to attribute.",
    "ca-barrel-omits": "The component is missing from the index barrel, so the public entry omits it.",
    "ca-deep-import": "The import reaches past the barrel into an internal file instead of the index.",
    "ca-duplicate-subtree": "This markup is a duplicate of the sibling block; extract a shared component.",
    "ca-inline-primitive": "This inline element reimplements the existing shared primitive.",
    "ca-prop-drilling": "The prop is drilled through an intermediate component that only passes it through.",
    "conditional-test-logic": "The test has conditional logic: an if statement guards the assertion.",
    "eager-test": "This eager test checks multiple behaviors in one test.",
    "fp-array-push": "push mutates the caller's array in place; use a spread instead.",
    "fp-array-reverse": "reverse mutates the array in place; use toReversed or copy first.",
    "fp-array-shift": "shift mutates the array in place; use slice instead.",
    "fp-array-sort": "sort mutates the array in place; copy it or use toSorted.",
    "fp-array-splice": "splice mutates the array in place; use slice instead.",
    "fp-buried-effect": "A console log is a buried side effect in an otherwise pure function.",
    "fp-global-state": "The function mutates shared global state, a side effect.",
    "fp-let-never-reassigned": "This let is never reassigned; use const.",
    "fp-nondeterministic": "Date.now makes the function impure; pass the clock in as a parameter.",
    "fp-object-assign": "Object.assign mutates its target in place; spread into a new object.",
    "fp-param-assign": "The function assigns to its parameter, which mutates the caller's input.",
    "fp-param-delete": "delete on the argument mutates the caller's input; use rest to omit the key.",
    "fp-point-free-wrapper": "This wrapper only forwards its argument; pass the function directly.",
    "fp-var": "var is used where const should be; no-var.",
    "mystery-guest": "The test reads an external file it does not create, a mystery guest.",
    "prov-magic-assertion-uncited": "The assertion expects a magic value with no comment or evidence that a human verified it against the spec.",
    "prov-circular-expectation": "The expected value was copied from the output of the implementation, so the assertion is circular.",
    "prov-autogenerated-unreviewed": "This assertion was generated by mutation-kill and carries no sign that a human reviewed it.",
    "prov-rationale-drop": "This non-obvious decision has no rationale comment or ADR explaining it.",
    "prov-magic-constant-bare": "The literal is a magic constant with no comment, so a cleanup pass could change it.",
    "prov-field-order-bare": "The field order matters for the wire format but nothing says so.",
    "prov-encoding-assumption-bare": "The Unicode normalization form is an encoding assumption with no comment.",
    "prov-fixture-value-bare": "This fixture value is spec-mandated but looks arbitrary, and nothing says so.",
    "react-callback-unmemoized": "The callback is a new function every render; wrap it in useCallback.",
    "react-context-unstable": "The provider value is a new object every render, so every consumer re-renders.",
    "react-effect-self-write": "The effect writes state it depends on, which can loop forever.",
    "react-empty-deps": "The empty dependency array leaves the effect with stale values from mount.",
    "react-missing-cleanup": "The effect has no cleanup, so the listener leaks.",
    "react-missing-dep": "A value the effect reads is missing from its dependencies, so it goes stale.",
    "react-no-deps-array": "The effect has no dependency array, so it runs on every render.",
    "react-ref-write-in-render": "The ref is written during render, a side effect that belongs in an effect.",
    "react-setstate-in-render": "setState is called during render, which causes an infinite loop.",
    "react-stale-timer": "The setInterval closure captures stale state; use a functional updater.",
    "react-unstable-prop": "The inline object is a new reference every render, so the memoized child re-renders.",
    "react-whole-object-dep": "The dependency is the whole object when only one field is read; narrow it.",
    "real-sleep": "The test calls sleep, which makes it a slow test on real time.",
    "stub-call-check": "The assert_called check overspecifies the interaction instead of the behavior.",
    "te-role-preamble": "The file opens with a role preamble: You are an expert engineer.",
    "te-filler": "The rule has conversational filler: Please note that it is important to.",
    "te-hedging": "The rule is hedged with might want, so it is not a direct imperative.",
    "te-verbose-rule": "The rule is over 200 characters, a verbose rule that should be shorter.",
    "te-explain-first": "A verbose explanation comes before the instructions it introduces.",
    "te-ascii-diagram": "The CLAUDE.md holds a large ASCII diagram.",
    "te-procedure-inline": "This multi-step procedure belongs in a skill, not in CLAUDE.md.",
    "te-duplicate-rule": "This rule is a duplicate of the rule above it, restated in other words.",
    "te-nested-bullets": "The bullets are nested four levels deep; flatten them.",
    "te-paragraph-form": "The rules are written as a paragraph and should be a bulleted list.",
    "te-example-overload": "There are four examples of one rule, more than three.",
    "te-command-docs": "These command docs restate the scripts in package.json.",
    "te-commented-code": "The commented-out code is dead code and should be deleted.",
    "te-tutorial-comment": "This tutorial comment belongs in docs, not in the source.",
    "te-verbose-jsdoc": "The JSDoc comment is over 15 lines long.",
    "te-duplicate-code": "This function is a copy of another function under a new name.",
    "unseeded-rng": "The random generator is unseeded, so the test is flaky and non-deterministic.",
    "vue-composable-plain-arg": "The composable takes a plain value, so it loses reactivity; accept a ref.",
    "vue-computed-side-effect": "This computed has a side effect, so it is not pure.",
    "vue-computed-writes-state": "The computed writes state, which a pure computed must not do.",
    "vue-destructure-reactive": "Destructuring the reactive object loses reactivity; use toRefs.",
    "vue-effect-self-write": "The effect writes a ref it reads, which can loop forever.",
    "vue-listener-leak": "The listener is never removed in onUnmounted, so it leaks.",
    "vue-missing-value": "The ref is used without .value, so it is not unwrapped and is always truthy.",
    "vue-reactive-primitive": "reactive() cannot track a primitive; use ref().",
    "vue-spread-reactive": "Spreading the reactive object loses reactivity; use toRefs.",
    "vue-store-direct-mutation": "The component mutates store state directly and bypasses the mutation commit.",
    "vue-subscription-leak": "The subscription is never closed in onUnmounted, so it leaks.",
    "vue-undeclared-data": "The property is not declared in data(), so it is not reactive.",
    "vue-watch-no-deep": "The watch is not deep, so it misses nested mutation.",
    "vue-watch-plain-source": "The watch source is a plain value, so the watcher never fires; use a getter.",
    "vue-watch-stop-leak": "The stop handle of the watch is dropped, so it is never disposed and leaks.",
    "sql-breaking-column-change": "The rename breaks the previous release, which still uses the old column; expand and contract instead.",
    "sql-distinct-masks-join": "DISTINCT masks the duplicate rows the join repeats; use EXISTS instead.",
    "sql-function-on-column": "The function wraps the column, so the index cannot be used and the query does a full scan.",
    "sql-implicit-conversion": "The character column is compared to a number, an implicit conversion; quote the value.",
    "sql-implicit-cross-join": "The comma join has no join condition, a cartesian product that multiplies the rows.",
    "sql-index-not-concurrent": "The index is built without CONCURRENTLY, which blocks writes to the table.",
    "sql-insert-select-star": "INSERT with SELECT * depends on the column order of the source; name the columns.",
    "sql-leading-wildcard": "The leading wildcard stops the index from being used, a full scan; match a prefix.",
    "sql-nolock": "The NOLOCK hint reads uncommitted rows, so the query can return dirty data.",
    "sql-not-in-subquery": "NOT IN returns nothing when the subquery column is nullable; use NOT EXISTS.",
    "sql-not-null-no-default": "The NOT NULL column has no default, so adding it fails on existing rows.",
    "sql-null-equality": "Comparing with NULL through an operator is never true; use IS NULL.",
    "sql-ordinal-reference": "The ordinal in GROUP BY names a select list position; use the column name.",
    "sql-positional-insert": "The INSERT has no column list, so values map to columns by position.",
    "sql-select-star": "The view uses SELECT *, so a schema change alters its columns; name the columns.",
    "sql-type-narrowing": "The change narrows the column type, so it can truncate stored values.",
    "sql-unbounded-write": "The statement has no WHERE clause, so it changes every row.",
    "setup-agent-name-invalid": "The agent name has uppercase letters, so it breaks the lowercase kebab-case name pattern.",
    "setup-agent-name-missing": "The agent has no name field, which is required.",
    "setup-agent-description-missing": "The agent has no description, which is required.",
    "setup-agent-description-empty": "The agent description is empty.",
    "setup-agent-model-invalid": "The model value is not a recognized alias or full model ID.",
    "setup-agent-effort-invalid": "The effort value is not one of low, medium, high, xhigh or max.",
    "setup-agent-memory-invalid": "The memory value must be user, project or local.",
    "setup-agent-background-invalid": "The background value must be true or false.",
    "setup-agent-isolation-invalid": "The isolation value must be worktree.",
    "setup-agent-color-invalid": "The color value is not one of the allowed colors.",
    "setup-agent-maxturns-invalid": "The maxTurns value must be a positive integer.",
    "setup-agent-unsupported-field": "permissionMode is ignored for plugin agents, so it has no effect.",
    "setup-agent-unknown-field": "This frontmatter key is unknown and not in the official field list.",
    "setup-path-missing": "The path in CLAUDE.md does not exist in the project.",
    "setup-command-wrong": "The documented command is not a script or target the manifest defines.",
    "setup-skill-path-wrong": "The skill step names a file that does not exist.",
    "setup-skill-command-wrong": "The skill step runs a command that the manifest does not define.",
    "setup-section-overview-drop": "CLAUDE.md has no project overview.",
    "setup-section-architecture-drop": "CLAUDE.md has no architecture section.",
    "setup-section-structure-drop": "The directory structure is undocumented in CLAUDE.md.",
    "setup-section-commands-drop": "CLAUDE.md has no commands section.",
    "setup-section-conventions-drop": "CLAUDE.md has no coding conventions.",
    "setup-rule-conflict": "This rule conflicts with another rule in CLAUDE.md.",
    "setup-rule-vague": "This rule is too vague to act on.",
    "ro-rule-duplicated": "This rule is already defined in a helper; the copy duplicates the same logic instead of calling it.",
    "ro-helper-bypassed": "This inline expression repeats an existing helper; call the helper instead.",
    "ro-reinvented-sum": "The accumulator loop reinvents the built-in sum().",
    "ro-reinvented-minmax": "This hand-written scan reinvents the built-in max() or min().",
    "ro-reinvented-any-all": "The loop with an early return reinvents the built-in any() or all().",
    "ro-dead-unused-variable": "This variable is assigned but never used.",
    "ro-dead-commented-code": "This commented-out code is dead code; delete it.",
    "ro-dead-unreachable": "The statement after the return is unreachable dead code.",
    "ro-deep-nesting": "The guard clauses are nested four levels deep; use continue to flatten them.",
}


def first_label_of_each_kind() -> dict[str, tuple[str, str, dict]]:
    found: dict[str, tuple[str, str, dict]] = {}
    for stem, lens, block, label in PLANTED:
        found.setdefault(kind_of(block), (stem, lens, label))
    return found


def kind_of(block: dict) -> str:
    return block["_calibration"]["mutation"].partition(":")[0]


def test_the_wording_table_names_every_planted_kind_and_no_other():
    assert set(NATURAL_WORDING) == set(first_label_of_each_kind())


@cache
def spec_of(stem: str, lens: str) -> dict:
    entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
    return grading_spec(lens, entry).spec


def matches_label(stem: str, lens: str, label: dict, **finding) -> bool:
    """True when the finding, at the label's severity, satisfies the case's label."""
    report = {
        "severity": label["severityAnyOf"][0],
        "category": "unrelated",
        "suggestedFix": "Fix it.",
        **finding,
    }
    failures = grade_finding_ids(
        spec_of(stem, lens), {"issues": [report], "status": "warn"}
    )
    return not [f for f in failures if "no finding matches" in f]


CRITERION_WORDING = re.compile(r"^(criterion #?\d+|AC-?\d+)$")


def each_label(check) -> list[str]:
    """The ids of the labels `check(stem, lens, block, label)` returns a problem for."""
    return [
        f"{stem}: {label['id']}: {problem}"
        for stem, lens, block, label in PLANTED
        if (problem := check(stem, lens, block, label))
    ]


def test_every_planted_label_has_a_place():
    def check(stem, lens, block, label):
        return None if label.get("near", {}).get("places") else "no place"

    assert each_label(check) == []


def test_the_natural_wording_of_the_kind_at_a_changed_line_matches_every_label():
    def check(stem, lens, block, label):
        wording = NATURAL_WORDING[kind_of(block)]
        for place in label["near"]["places"]:
            if not matches_label(
                stem,
                lens,
                label,
                message=wording,
                file=place["file"],
                line=place["line"],
            ):
                return f"misses {place}"
        return None

    assert each_label(check) == []


def test_the_natural_wording_with_a_site_name_and_no_line_matches_every_label():
    def check(stem, lens, block, label):
        wording = NATURAL_WORDING[kind_of(block)]
        for name in label["near"].get("names", []):
            if not matches_label(
                stem, lens, label, message=f"{wording} It is `{name}`.", file="x.py"
            ):
                return f"misses {name!r}"
        return None

    assert each_label(check) == []


def test_the_natural_wording_elsewhere_that_names_nothing_matches_no_label():
    def check(stem, lens, block, label):
        wording = NATURAL_WORDING[kind_of(block)]
        found = matches_label(
            stem, lens, label, message=wording, file="unrelated.py", line=1
        )
        return "matches anywhere" if found else None

    assert each_label(check) == []


def test_a_finding_that_names_only_the_site_or_sits_at_it_but_says_something_else_matches_no_label():
    def check(stem, lens, block, label):
        near = label["near"]
        for name in near.get("names", []):
            if CRITERION_WORDING.match(name):
                continue  # a criterion number is what tells one unmet criterion from another
            if matches_label(stem, lens, label, message=f"{name} {UNRELATED}"):
                return f"the name {name!r} alone matches"
        place = near["places"][0]
        if matches_label(
            stem, lens, label, message=UNRELATED, file=place["file"], line=place["line"]
        ):
            return "the place alone matches"
        return None

    assert each_label(check) == []


def test_a_report_a_few_lines_off_still_matches_but_not_past_the_window():
    def check(stem, lens, block, label):
        wording = NATURAL_WORDING[kind_of(block)]
        code = [p for p in label["near"]["places"] if "within" not in p]
        if not code:
            return None
        window = label["near"]["within"]
        place = max(code, key=lambda p: p["line"])
        reach = {
            offset: matches_label(
                stem,
                lens,
                label,
                message=wording,
                file=place["file"],
                line=place["line"] + offset,
            )
            for offset in (window, window + 1)
        }
        if not reach[window]:
            return f"misses a report {window} lines after {place}"
        if reach[window + 1]:
            return f"matches a report {window + 1} lines after {place}"
        return None

    assert each_label(check) == []


def test_every_label_has_the_window_of_its_lens():
    windows = {(lens, label["near"]["within"]) for _, lens, _, label in PLANTED}

    assert {w for lens, w in windows if lens == "spec-compliance-review"} == {0}
    assert {w for lens, w in windows if lens != "spec-compliance-review"} == {5}


def test_a_report_on_the_line_beside_a_criterion_in_the_spec_matches_no_spec_label():
    def check(stem, lens, block, label):
        wording = NATURAL_WORDING[kind_of(block)]
        for place in label["near"]["places"]:
            if place.get("within") != 0:
                continue
            for line in (place["line"] - 1, place["line"] + 1):
                if matches_label(
                    stem,
                    lens,
                    label,
                    message=wording,
                    file=place["file"],
                    line=line,
                ):
                    return f"matches {place['file']} line {line}"
        return None

    spec_places = [
        place
        for _, _, _, label in PLANTED
        for place in label["near"]["places"]
        if place.get("within") == 0
    ]

    assert len(spec_places) > 50
    assert each_label(check) == []


def criterion_numbers(label: dict) -> list[int]:
    return [
        int(number)
        for name in label["near"].get("names", [])
        for number in re.findall(r"^criterion (\d+)$", name)
    ]


def test_a_report_of_any_other_criterion_at_another_place_matches_no_spec_label():
    spec_labels = [item for item in PLANTED if criterion_numbers(item[3])]
    problems = [
        f"{stem}: {label['id']}: criterion {other}"
        for stem, lens, block, label in spec_labels
        for other in range(1, 21)
        if other != criterion_numbers(label)[0]
        and matches_label(
            stem,
            lens,
            label,
            message=(
                f"{NATURAL_WORDING[kind_of(block)]} This breaks criterion {other}."
            ),
            file="unrelated.py",
            line=1,
        )
    ]

    assert len(spec_labels) > 50
    assert problems == []


def test_a_report_of_another_criterion_next_to_the_code_place_matches_no_spec_label():
    def check(stem, lens, block, label):
        numbers = criterion_numbers(label)
        if not numbers:
            return None
        other = (
            f"{NATURAL_WORDING[kind_of(block)]} This breaks criterion {numbers[0] + 1}."
        )
        for place in label["near"]["places"]:
            if "within" in place:
                continue
            for line in (place["line"] - 1, place["line"] + 1):
                if distance_to_places(label, place["file"], line) == 0:
                    continue
                if matches_label(
                    stem, lens, label, message=other, file=place["file"], line=line
                ):
                    return f"matches {place['file']} line {line}"
        return None

    assert len([item for item in PLANTED if criterion_numbers(item[3])]) > 50
    assert each_label(check) == []


def test_a_report_of_the_other_removed_test_kind_does_not_satisfy_a_removed_test_label():
    swapped = {"drop-edge-test": "drop-error-test", "drop-error-test": "drop-edge-test"}

    def check(stem, lens, block, label):
        other = swapped.get(kind_of(block))
        if other is None:
            return None
        place = label["near"]["places"][0]
        if matches_label(
            stem,
            lens,
            label,
            message=NATURAL_WORDING[other],
            file=place["file"],
            line=place["line"],
        ):
            return f"a {other} report at {place['file']} line {place['line']} matches"
        return None

    kinds = {kind_of(block) for _, _, block, _ in PLANTED}
    assert set(swapped) <= kinds
    assert each_label(check) == []


def test_no_keyword_of_a_removed_test_kind_satisfies_a_label_of_the_other():
    edge = first_label_of_each_kind()["drop-edge-test"]
    error = first_label_of_each_kind()["drop-error-test"]

    for (stem, lens, label), (_, _, other) in ((edge, error), (error, edge)):
        place = label["near"]["places"][0]
        for keyword in other["anyOf"]:
            assert not matches_label(
                stem,
                lens,
                label,
                message=f"{keyword}.",
                file=place["file"],
                line=place["line"],
            ), keyword


def test_the_spec_labels_name_their_criterion_in_every_usual_wording():
    wanted = {"criterion {n}", "criterion #{n}", "AC{n}", "AC-{n}"}
    problems = []
    for stem, lens, _, label in PLANTED:
        if lens != "spec-compliance-review" or "criterion" not in str(label["near"]):
            continue
        names = set(label["near"].get("names", []))
        number = next(
            n for name in names for n in re.findall(r"^criterion (\d+)$", name)
        )
        if not {w.format(n=number) for w in wanted} <= names:
            problems.append(stem)

    assert problems == []


# --- a name must identify the site, not the file -----------------------------------


def mutant_files(stem: str) -> dict[str, str]:
    root = FIXTURES / stem
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def functions_of(text: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def identifiers_of(code: ast.AST) -> set[str]:
    """The names and attributes the code mentions: the words a report about it quotes."""
    return {
        node.id if isinstance(node, ast.Name) else node.attr
        for node in ast.walk(code)
        if isinstance(node, ast.Name | ast.Attribute)
    }


def holds(path: str, place_file: str) -> bool:
    return path == place_file or path.endswith("/" + place_file)


def distance_to_places(label: dict, path: str, line: int) -> int:
    window = label["near"]["within"]
    nearest = [
        max(abs(line - place["line"]) - place.get("within", window), 0)
        for place in label["near"]["places"]
        if holds(path, place["file"])
    ]
    return min(nearest, default=10**6)


def site_functions(stem: str, label: dict) -> list[tuple[str, ast.AST]]:
    """The functions that hold a place of the label: the site's own scope."""
    return [
        (path, function)
        for path, text in mutant_files(stem).items()
        if path.endswith(".py")
        for function in functions_of(text)
        if any(
            holds(path, place["file"])
            and function.lineno <= place["line"] <= function.end_lineno
            for place in label["near"]["places"]
        )
    ]


# A removed test's subject is deliberately kept: a report that the subject is no longer
# tested is correct wherever it quotes the subject.
SUBJECT_KINDS = {"drop-edge-test", "drop-error-test"}


def stored_names(label: dict) -> set[str]:
    return {name.strip("`().") for name in label["near"].get("names", [])}


def deliberate_names(stem: str, lens: str, block: dict, label: dict) -> set[str]:
    """The names a label keeps although other code mentions them too."""
    names = {function.name for _, function in site_functions(stem, label)}
    stored = stored_names(label)
    if kind_of(block) in SUBJECT_KINDS:
        module_texts = [
            text
            for path, text in mutant_files(stem).items()
            if path.endswith(".py") and not Path(path).name.startswith("test_")
        ]
        defined = {f.name for text in module_texts for f in functions_of(text)}
        attributes = {
            node.attr
            for text in module_texts
            for node in ast.walk(ast.parse(text))
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)
        }
        names |= stored & (defined | attributes)
    if lens == "spec-compliance-review":
        # The changed or compared constant, and a function the specification requires.
        names |= {name for name in stored if name.isupper()}
        if kind_of(block) == "delete-function":
            names |= stored
    return names


def other_code(stem: str, label: dict) -> list[tuple[str, str, ast.stmt]]:
    """`(path, name, statement)` of each function and module-level statement that holds no place."""
    spans = [(p, f.lineno, f.end_lineno) for p, f in site_functions(stem, label)]
    found = []
    for path, text in mutant_files(stem).items():
        if not path.endswith(".py"):
            continue
        statements = [
            (node, "the module")
            for node in ast.parse(text).body
            if not isinstance(
                node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
            )
        ]
        statements += [(node, node.name) for node in functions_of(text)]
        found += [
            (path, name, node)
            for node, name in statements
            if not any(
                p == path and first <= node.lineno and node.end_lineno <= last
                for p, first, last in spans
            )
            and not any(
                holds(path, place["file"])
                and node.lineno <= place["line"] <= node.end_lineno
                for place in label["near"]["places"]
            )
        ]
    return found


def report_about(text: str, node: ast.stmt, name: str, unsaid: set[str]) -> str:
    """What a report about `node` may quote: its name, its source and its identifiers.

    A name in `unsaid` is left out, but not the name of `node` itself: a method that
    shares the site function's name is still other code.
    """
    source = "\n".join(text.splitlines()[node.lineno - 1 : node.end_lineno])
    for word in unsaid:
        source = re.sub(rf"\b{re.escape(word)}\b", "", source)
    forms = [
        form
        for word in sorted((identifiers_of(node) - unsaid) | {name})
        for form in (f"`{word}`", f"{word}(", f"x.{word}")
    ]
    return f"{source} {' '.join(forms)}"


def other_code_problems(stem: str, lens: str, block: dict, label: dict) -> list[str]:
    unsaid = deliberate_names(stem, lens, block, label)
    files = mutant_files(stem)
    problems = []
    subjects = unsaid if kind_of(block) in SUBJECT_KINDS else set()
    for path, name, node in other_code(stem, label):
        if name in subjects:
            continue  # the removed test's subject, or a neighbour of the removed test
        outside = [
            line
            for line in range(node.lineno, node.end_lineno + 1)
            if distance_to_places(label, path, line) > 0
        ]
        report = {
            "message": f"{NATURAL_WORDING[kind_of(block)]} "
            f"{report_about(files[path], node, name, unsaid)}",
            "file": path,
        }
        if outside:
            report["line"] = outside[0]
        if matches_label(stem, lens, label, **report):
            problems.append(f"{stem}: {label['id']}: {name} in {path}:{node.lineno}")
    return problems


def test_a_report_about_other_code_of_the_files_matches_no_label():
    problems = [
        problem
        for stem, lens, block, label in PLANTED
        for problem in other_code_problems(stem, lens, block, label)
    ]

    assert problems == []


def test_a_single_word_name_is_stored_only_in_its_code_forms():
    """A bare `release` would credit any report whose prose uses the word."""

    def check(stem, lens, block, label):
        names = label["near"].get("names", [])
        bare = [name for name in names if re.fullmatch(r"[a-z]+", name)]
        return f"stores {bare} as prose words" if bare else None

    assert any("`" in str(label["near"].get("names")) for _, _, _, label in PLANTED)
    assert each_label(check) == []


# The site of these kinds is a function the mutant no longer has.
REMOVED_FUNCTION_KINDS = {"delete-function", "drop-edge-test", "drop-error-test"}


def test_a_report_that_names_only_the_site_function_matches_its_label():
    checked = 0

    def check(stem, lens, block, label):
        nonlocal checked
        functions = {function.name for _, function in site_functions(stem, label)}
        if not functions or kind_of(block) in REMOVED_FUNCTION_KINDS:
            return None
        checked += 1
        own = [
            name
            for name in label["near"].get("names", [])
            if name.strip("`().").rpartition(".")[2] in functions
        ]
        if not own:
            return f"stores none of {sorted(functions)}"
        wording = NATURAL_WORDING[kind_of(block)]
        if not matches_label(stem, lens, label, message=f"{wording} See {own[0]}."):
            return f"does not match a report that names {own[0]}"
        return None

    problems = each_label(check)

    assert checked > 500
    assert problems == []


def test_a_label_of_a_removed_function_names_it_or_its_subject():
    def check(stem, lens, block, label):
        if kind_of(block) not in REMOVED_FUNCTION_KINDS:
            return None
        names = [
            name
            for name in label["near"].get("names", [])
            if not CRITERION_WORDING.match(name)
        ]
        return None if names else "names neither"

    assert each_label(check) == []
