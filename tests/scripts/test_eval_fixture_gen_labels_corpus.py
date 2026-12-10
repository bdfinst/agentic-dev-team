"""What every generated `lv-*` case claims, checked across the whole corpus.

A case measures whether a review lens catches one planted defect, so a label that
a report of something else satisfies, or a mutant that crashes instead of showing
the defect, corrupts the measurement. These checks read the committed fixtures
and expected entries.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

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
    allowed = {"message", "suggestedFix", "category"}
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
    "gt-to-ge": "Off-by-one at the boundary: `>=` now includes the limit.",
    "ge-to-gt": "Off-by-one at the boundary: the comparison is now strict and drops the equal case.",
    "le-to-lt": "Off-by-one at the boundary: the comparison is now exclusive.",
    "lt-to-le": "Off-by-one at the boundary: `<=` now includes the limit.",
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
    "change-limit": "Acceptance criterion 3 is not met: the limit is one more than the specification says.",
    "flip-boundary": "Criterion 2 is not met: the boundary is now inclusive.",
    "drop-validation": "The requirement to reject blank input is no longer enforced.",
    "wrong-status": "Acceptance criterion 4 is not met: the endpoint returns the wrong status code.",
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
}


def first_label_of_each_kind() -> dict[str, tuple[str, str, dict]]:
    found: dict[str, tuple[str, str, dict]] = {}
    for stem, lens, block, label in PLANTED:
        kind = block["_calibration"]["mutation"].partition(":")[0]
        found.setdefault(kind, (stem, lens, label))
    return found


def test_the_wording_table_names_every_planted_kind_and_no_other():
    assert set(NATURAL_WORDING) == set(first_label_of_each_kind())


@pytest.mark.parametrize("kind", sorted(NATURAL_WORDING))
def test_a_reviewer_wording_of_each_defect_kind_still_matches_its_label(kind: str):
    stem, lens, label = first_label_of_each_kind()[kind]
    entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
    finding = {
        "severity": label["severityAnyOf"][0],
        "file": "module.py",
        "category": "unrelated",
        "line": 1,
        "message": NATURAL_WORDING[kind],
        "suggestedFix": "Fix it.",
    }

    failures = grade_finding_ids(
        grading_spec(lens, entry).spec, {"issues": [finding], "status": "warn"}
    )

    assert not [f for f in failures if "no finding matches" in f], NATURAL_WORDING[kind]
