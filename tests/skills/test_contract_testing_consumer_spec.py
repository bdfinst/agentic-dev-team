"""The consumer-spec stop of the contract-testing skill.

`references/rest/consumer-spec.md` says a consumer run needs the provider's
published spec (a path or a URL) and a pinned version, and that a run without
either stops before it writes a file. These tests show that:

- a run with both inputs goes on, for a path and for a URL, and for each form of
  pin: a tag, a commit id, a semantic version;
- a run with a missing, empty, or floating input stops, and the stop names each
  input that is not usable and no other;
- the stop writes nothing: the tree of a real git repo is the same after it, as
  `contract_report.py tree record` and `tree verify` judge;
- the documented state lines, hints, and floating names are the ones the
  evaluator prints; and
- each rule can fail: an evaluator that writes a file, or that leaves an input
  out of the message, fails the check.

The oracle section holds the stop text of each case as a literal, written by hand
from the reference, and calls no evaluator for its expected values.

No test starts a tool or a container, opens a spec file, or fetches a URL."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from contract_testing_consumer_spec_evaluator import (
    FLOATING_NAMES,
    consumer_spec_stop,
)
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    h2_section,
    table_rows,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from contract_report import RESULT_PREFIX, main

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
DOC = (SKILL_DIR / "references" / "rest" / "consumer-spec.md").read_text(
    encoding="utf-8"
)
FIXTURE_REPO = (
    Path(__file__).parent / "fixtures" / "contract_testing" / "consumer-spec"
) / "consumer-repo"

Evaluator = Callable[[Path, str | None, str | None], str | None]

AUDIT_LOG = ".claude/metrics/config-changelog.jsonl"
STOP_RESULT = f"{RESULT_PREFIX}blocked"
HEADER = re.compile(r"\[consumer spec\] (\d) of 2 inputs missing")
TAIL = re.compile(r"The skill wrote no test\. Inputs missing: (\d)\.")
NEXT = re.compile(
    r'Next: /contract-testing "<target>" --component "<component>" '
    r'--provider-spec "([^"]*)" --spec-version "([^"]*)"'
)


# --- what the reference documents -------------------------------------------


def documented_stop_rows() -> dict[str, tuple[str, str]]:
    """Input state -> (state line, hint), from the table of the stop section."""
    rows = table_rows(h2_section(DOC, "Consumer-spec stop"))
    return {
        row["Input"]: (row["State line"].strip("`"), row["Fix hint"].strip("`"))
        for row in rows
    }


def documented_floating_names() -> set[str]:
    (sentence,) = re.findall(r"The names are (.+?)\.", DOC)
    return set(re.findall(r"`([a-z]+)`", sentence))


# --- the check a stop must pass ---------------------------------------------


def stop_problems(text: str | None, spec: str | None, version: str | None) -> list[str]:
    """Why `text` is not the stop for these inputs. Empty when the stop has the
    header, one state line and one hint for each unusable input in the documented
    order, no line for a usable input, the no-test line, the rerun command, and
    the `blocked` result line last."""
    if text is None:
        return ["the run did not stop"]
    rows = documented_stop_rows()
    spec_row = rows["Provider spec"]
    absent, floating = (
        rows["Spec version, absent or empty"],
        rows["Spec version, a floating name"],
    )
    expected: list[tuple[str, str]] = []
    if not (spec and spec.strip()):
        expected.append(spec_row)
    value = (version or "").strip()
    if not value:
        expected.append(absent)
    elif value.lower() in documented_floating_names():
        expected.append((floating[0].replace("<value>", value), floating[1]))
    lines = text.splitlines()
    problems = []
    header, tail = HEADER.fullmatch(lines[0]), TAIL.fullmatch(lines[-3])
    if header is None or int(header[1]) != len(expected):
        problems.append(f"header does not say {len(expected)} of 2 inputs missing")
    if tail is None or int(tail[1]) != len(expected):
        problems.append(f"no-test line does not say {len(expected)}")
    body = lines[1:-3]
    want = [line for state, hint in expected for line in (state, f"  Fix: {hint}")]
    if body != want:
        problems.append(f"groups are {body}, expected {want}")
    nxt = NEXT.fullmatch(lines[-2])
    if nxt is None:
        problems.append("no rerun command")
    else:
        usable_spec = spec.strip() if spec and spec.strip() else "<path or URL>"
        usable_version = (
            value
            if value and value.lower() not in documented_floating_names()
            else "<version>"
        )
        if nxt.groups() != (usable_spec, usable_version):
            problems.append(f"rerun command holds {nxt.groups()}")
    if [ln for ln in lines if ln.startswith(RESULT_PREFIX)] != [STOP_RESULT]:
        problems.append("not exactly one blocked result line")
    if lines[-1] != STOP_RESULT:
        problems.append("the result line is not last")
    return problems


# --- a run against a real git repo ------------------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE_REPO, root)
    git(root, "init", "-q")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    return root


def tree_verify(repo: Path, record: Path, capsys) -> tuple[int, str]:
    capsys.readouterr()
    code = main(["tree", "verify", str(repo), str(record), "--allow", AUDIT_LOG])
    return code, capsys.readouterr().out


def run_and_check_tree(
    repo: Path, evaluator: Evaluator, spec, version, tmp_path, capsys
) -> tuple[str | None, int, str]:
    """Record the tree, run the evaluator, verify the tree. Returns the stop
    text (or None when the run goes on), the verify exit code, and its output."""
    record = tmp_path / "tree-hashes.json"
    assert main(["tree", "record", str(repo), str(record)]) == 0
    text = evaluator(repo, spec, version)
    code, out = tree_verify(repo, record, capsys)
    return text, code, out


def good(_target: Path, spec, version):
    return consumer_spec_stop(spec, version)


# --- both inputs present: the run goes on -----------------------------------

PRESENT = {
    "a path and a tag": ("specs/orders.yaml", "v1.4.0"),
    "a path and a semantic version": ("specs/orders.yaml", "1.4.0"),
    "a path and a commit id": ("specs/orders.yaml", "3f9c2ab"),
    "an https URL and a tag": ("https://example.test/orders/openapi.yaml", "v1.4.0"),
    "an http URL and a commit id": ("http://example.test/openapi.json", "3f9c2ab"),
    "a tag that only contains a floating word": (
        "specs/orders.yaml",
        "v1.4.0-main-fix",
    ),
}


@pytest.mark.parametrize("name", PRESENT)
def test_a_run_with_a_path_or_url_and_a_pinned_version_goes_on(
    name, repo, tmp_path, capsys
):
    spec, version = PRESENT[name]
    text, code, out = run_and_check_tree(repo, good, spec, version, tmp_path, capsys)
    assert (text, code, out) == (None, 0, "")


# --- independent oracles: the stop text of each case, written by hand -------

NEXT_BOTH_PLACEHOLDERS = (
    'Next: /contract-testing "<target>" --component "<component>" '
    '--provider-spec "<path or URL>" --spec-version "<version>"'
)
SPEC_FIX = (
    "  Fix: give the path or URL of the provider's published OpenAPI file "
    "with --provider-spec."
)
VERSION_FIX = (
    "  Fix: give a pinned version of that spec, as a tag, a commit id, or a "
    "semantic version, with --spec-version."
)
FLOATING_FIX = VERSION_FIX + " latest, main, master, and head are not pinned."


def stop(*lines: str) -> str:
    return "\n".join([*lines, STOP_RESULT]) + "\n"


ORACLE = {
    "no spec": (
        (None, "v1.4.0"),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "provider spec: missing",
            SPEC_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "<path or URL>" --spec-version "v1.4.0"',
        ),
    ),
    "an empty spec": (
        ("", "v1.4.0"),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "provider spec: missing",
            SPEC_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "<path or URL>" --spec-version "v1.4.0"',
        ),
    ),
    "a spec of white space": (
        ("   ", "v1.4.0"),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "provider spec: missing",
            SPEC_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "<path or URL>" --spec-version "v1.4.0"',
        ),
    ),
    "no version": (
        ("specs/orders.yaml", None),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "spec version: missing",
            VERSION_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "specs/orders.yaml" --spec-version "<version>"',
        ),
    ),
    "neither input": (
        (None, None),
        stop(
            "[consumer spec] 2 of 2 inputs missing",
            "provider spec: missing",
            SPEC_FIX,
            "spec version: missing",
            VERSION_FIX,
            "The skill wrote no test. Inputs missing: 2.",
            NEXT_BOTH_PLACEHOLDERS,
        ),
    ),
    "the version latest": (
        ("https://example.test/openapi.yaml", "latest"),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "spec version: not pinned (latest)",
            FLOATING_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "https://example.test/openapi.yaml" '
            '--spec-version "<version>"',
        ),
    ),
    "the version main in capitals": (
        ("specs/orders.yaml", "MAIN"),
        stop(
            "[consumer spec] 1 of 2 inputs missing",
            "spec version: not pinned (MAIN)",
            FLOATING_FIX,
            "The skill wrote no test. Inputs missing: 1.",
            'Next: /contract-testing "<target>" --component "<component>" '
            '--provider-spec "specs/orders.yaml" --spec-version "<version>"',
        ),
    ),
    "no spec and the version latest": (
        (None, "latest"),
        stop(
            "[consumer spec] 2 of 2 inputs missing",
            "provider spec: missing",
            SPEC_FIX,
            "spec version: not pinned (latest)",
            FLOATING_FIX,
            "The skill wrote no test. Inputs missing: 2.",
            NEXT_BOTH_PLACEHOLDERS,
        ),
    ),
}


@pytest.mark.parametrize("name", ORACLE)
def test_a_run_with_a_missing_or_floating_input_stops_with_the_text_written_by_hand(
    name, repo, tmp_path, capsys
):
    (spec, version), expected = ORACLE[name]
    text, code, out = run_and_check_tree(repo, good, spec, version, tmp_path, capsys)
    assert text == expected
    assert stop_problems(text, spec, version) == []
    assert (code, out) == (0, "")


@pytest.mark.parametrize("name", ["master", "head", "HEAD", " latest "])
def test_each_floating_name_is_refused_whatever_its_letter_case(name):
    text = consumer_spec_stop("specs/orders.yaml", name)
    assert text is not None
    assert f"spec version: not pinned ({name.strip()})" in text.splitlines()


def test_the_floating_names_are_the_four_that_the_reference_lists():
    assert documented_floating_names() == {"latest", "main", "master", "head"}
    assert set(FLOATING_NAMES) == documented_floating_names()


def test_the_documented_state_lines_and_hints_are_what_the_evaluator_prints():
    rows = documented_stop_rows()
    printed = consumer_spec_stop(None, "latest")
    expected = [
        rows["Provider spec"][0],
        f"  Fix: {rows['Provider spec'][1]}",
        rows["Spec version, a floating name"][0].replace("<value>", "latest"),
        f"  Fix: {rows['Spec version, a floating name'][1]}",
    ]
    assert printed is not None and printed.splitlines()[1:5] == expected
    absent = consumer_spec_stop("specs/orders.yaml", None)
    assert absent is not None
    assert absent.splitlines()[1:3] == [
        rows["Spec version, absent or empty"][0],
        f"  Fix: {rows['Spec version, absent or empty'][1]}",
    ]


def test_the_stop_example_in_the_reference_is_the_stop_for_its_inputs():
    blocks = re.findall(r"```text\n(.*?)```", DOC, re.DOTALL)
    assert len(blocks) == 2
    assert blocks[0] == consumer_spec_stop(None, "latest")
    assert blocks[1] == consumer_spec_stop("specs/orders.yaml", None)


# --- seeded-bad evaluators: each rule must be able to fail ------------------


def writes_a_test_file(target: Path, spec, version):
    """Stops with the right text, but first writes a generated test."""
    out = target / "tests" / "test_orders_contract.py"
    out.parent.mkdir()
    out.write_text("def test_orders(): ...\n", encoding="utf-8")
    return consumer_spec_stop(spec, version)


def writes_a_report_file(target: Path, spec, version):
    (target / "contract-report.md").write_text("report\n", encoding="utf-8")
    return consumer_spec_stop(spec, version)


def leaves_out_the_spec_name(_target: Path, spec, version):
    text = consumer_spec_stop(spec, version)
    if text is None:
        return None
    return (
        "\n".join(ln for ln in text.splitlines() if "provider spec: missing" not in ln)
        + "\n"
    )


def leaves_out_the_version_name(_target: Path, spec, version):
    text = consumer_spec_stop(spec, version)
    if text is None:
        return None
    return text.replace("spec version: missing", "version unknown")


def accepts_latest(_target: Path, spec, version):
    return None if version == "latest" else consumer_spec_stop(spec, version)


@pytest.mark.parametrize(
    ("evaluator", "written"),
    [
        (writes_a_test_file, "tests/test_orders_contract.py"),
        (writes_a_report_file, "contract-report.md"),
    ],
)
def test_a_stop_that_writes_a_file_fails_the_tree_check(
    evaluator, written, repo, tmp_path, capsys
):
    _, code, out = run_and_check_tree(repo, evaluator, None, None, tmp_path, capsys)
    assert code != 0
    assert out.startswith(f"hard error: {written}: added during the run.")


@pytest.mark.parametrize(
    ("evaluator", "inputs"),
    [
        (leaves_out_the_spec_name, (None, "v1.4.0")),
        (leaves_out_the_version_name, ("specs/orders.yaml", None)),
        (accepts_latest, ("specs/orders.yaml", "latest")),
    ],
)
def test_a_stop_that_omits_a_name_or_lets_a_floating_version_through_fails_the_check(
    evaluator, inputs, repo
):
    assert stop_problems(evaluator(repo, *inputs), *inputs) != []
