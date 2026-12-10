"""Each row of the skill's tool-stacks table matches the recorded tool run.

The skill quotes the run's output as inline text and names no path into the
report, so this test is what ties the two together: a row's pin, mark, and
quoted output must equal what the report recorded for the same stack, test
type, and tool."""

from __future__ import annotations

import re

import pytest
from skill_doc_helpers import PLUGIN_ROOT, h2_section, table_rows

from _repo_root import REPO_ROOT

REPORT = REPO_ROOT / "docs/spikes/rest-contract-tools-spike.md"
STACKS_FILE = PLUGIN_ROOT / "skills/contract-testing/references/tool-stacks.md"
# The table's stack key, then the name the report gives that stack.
STACK_NAMES = {
    "spring-boot": "java",
    "node": "node",
    "dotnet": "csharp",
    "cli": "neutral",
}
# The table's test type, then the name the report gives that type.
TYPE_NAMES = {
    "Spec lint": "spec lint",
    "Breaking-change diff": "provider diff",
    "Provider conformance": "provider conformance",
    "Provider fuzzing": "provider fuzzing",
    "Consumer request validation": "consumer request validation",
    "Consumer tolerance": "consumer tolerance",
}
CODE_SPAN = re.compile(r"`([^`]+)`")
VERSION = re.compile(r"\d+\.\d+\.\d+")


def mismatches(stacks_text: str, report_text: str) -> list[str]:
    """Each way a tool-stacks row differs from the report: a row with no
    recorded run, a pin, mark, or install version that is not the recorded one,
    and a quoted span that is not in the recorded run of that row."""
    pins = {r["Tool"]: r["Pin"] for r in table_rows(h2_section(report_text, "Pins"))}
    runs = {
        (r["Stack"], r["Test type"], r["Tool"]): r
        for r in table_rows(h2_section(report_text, "Results"))
    }
    recorded_versions = set(pins.values())
    found = []
    for key, stack in STACK_NAMES.items():
        for row in table_rows(h2_section(stacks_text, key)):
            label = f"{key}/{row['Test type']}/{row['Tool']}"
            run = runs.get((stack, TYPE_NAMES[row["Test type"]], row["Tool"]))
            if run is None:
                found.append(f"{label}: no recorded run")
                continue
            if row["Pin"] != run["Version"] or row["Pin"] != pins.get(row["Tool"]):
                found.append(f"{label}: pin {row['Pin']} is not the recorded pin")
            if row["Mark"] != run["State"]:
                found.append(
                    f"{label}: mark {row['Mark']} but the run is {run['State']}"
                )
            recorded = " ".join(run.values())
            found += [
                f"{label}: quote not in the recorded run: {quote!r}"
                for quote in CODE_SPAN.findall(row["Evidence"])
                if quote not in recorded
            ]
            found += [
                f"{label}: install version {v} is no recorded pin"
                for v in VERSION.findall(row["Install"])
                if v not in recorded_versions
            ]
    return found


@pytest.fixture(scope="module")
def stacks_text() -> str:
    return STACKS_FILE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def report_text() -> str:
    return REPORT.read_text(encoding="utf-8")


def test_every_tool_stacks_row_matches_the_recorded_run(stacks_text, report_text):
    assert mismatches(stacks_text, report_text) == []


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        (
            "| spectral | suggested | 6.17.1 |",
            "| spectral | suggested | 6.17.0 |",
            "pin 6.17.0 is not the recorded pin",
        ),
        (
            "`4 generated, 4 passed`",
            "`5 generated, 5 passed`",
            "quote not in the recorded run: '5 generated, 5 passed'",
        ),
        (
            "`valid: POST /orders`",
            "`NO_METHOD_MATCHED_ERROR`",
            "quote not in the recorded run: 'NO_METHOD_MATCHED_ERROR'",
        ),
        (
            "| dredd | alternative | 14.1.0 | `npm install --save-exact dredd@14.1.0` | unverified |",
            "| dredd | alternative | 14.1.0 | `npm install --save-exact dredd@14.1.0` | verified |",
            "mark verified but the run is unverified",
        ),
        (
            "`npm install --save-exact @redocly/cli@2.89.0`",
            "`npm install --save-exact @redocly/cli@2.89.1`",
            "install version 2.89.1 is no recorded pin",
        ),
        (
            "| Consumer tolerance | wiremock |",
            "| Consumer tolerance | mockoon |",
            "no recorded run",
        ),
    ],
    ids=[
        "changed-pin",
        "invented-output",
        "output-of-another-run",
        "flipped-mark",
        "changed-install-version",
        "tool-with-no-run",
    ],
)
def test_the_comparison_fails_when_a_row_differs_from_the_report(
    stacks_text, report_text, old, new, expected
):
    assert old in stacks_text, old
    found = mismatches(stacks_text.replace(old, new, 1), report_text)
    assert any(expected in line for line in found), found
