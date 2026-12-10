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
# The modes of the report's stub provider. A row names one as the input of a run;
# it is not output, so it is not looked for in the excerpt.
STUB_MODES = {"conforming", "extra-field", "server-error"}
DOCKER_PULL = "docker pull "
IMAGE_ROW = re.compile(r"^\| `([^`]+)` \|", re.MULTILINE)


def span_is_recorded(
    span: str, tools: list[str], installed_with: dict[str, str], images: set[str]
) -> bool:
    """Whether an install command of a row is in the report: inside the
    `Installed with` cell of the row's tool or of a package it names, or, for a
    `docker pull`, an image of the report's Setup table."""
    if any(span in installed_with.get(t, "") for t in tools):
        return True
    return span.startswith(DOCKER_PULL) and span.removeprefix(DOCKER_PULL) in images


def mismatches(stacks_text: str, report_text: str) -> list[str]:
    """Each way a tool-stacks row differs from the report: a row with no
    recorded run, a pin or mark that is not the recorded one, an install command
    or version that is not the row's own or one of a package it names, and a
    quoted span that is not in the output excerpt of that row's run."""
    pin_rows = table_rows(h2_section(report_text, "Pins"))
    pins = {r["Tool"]: r["Pin"] for r in pin_rows}
    installed_with = {r["Tool"]: r["Installed with"] for r in pin_rows}
    images = set(IMAGE_ROW.findall(h2_section(report_text, "Setup")))
    runs = {
        (r["Stack"], r["Test type"], r["Tool"]): r
        for r in table_rows(h2_section(report_text, "Results"))
    }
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
            excerpt = run["Output excerpt"]
            found += [
                f"{label}: quote not in the recorded run: {quote!r}"
                for quote in CODE_SPAN.findall(row["Evidence"])
                if quote not in excerpt and quote not in STUB_MODES
            ]
            install = row["Install"]
            named = [t for t in pins if t in install]
            allowed = {row["Pin"]} | {pins[t] for t in named}
            found += [
                f"{label}: install version {v} is not the pin of {row['Tool']} "
                f"or of a package it names"
                for v in VERSION.findall(install)
                if v not in allowed
            ]
            found += [
                f"{label}: install command {span!r} is not recorded"
                for span in CODE_SPAN.findall(install)
                if not span_is_recorded(
                    span, [row["Tool"], *named], installed_with, images
                )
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
            "`valid: POST /orders`",
            "`exit 1`",  # in the run's Defect result cell, not in its excerpt
            "quote not in the recorded run: 'exit 1'",
        ),
        (
            "| dredd | alternative | 14.1.0 | `npm install --save-exact dredd@14.1.0` | unverified |",
            "| dredd | alternative | 14.1.0 | `npm install --save-exact dredd@14.1.0` | verified |",
            "mark verified but the run is unverified",
        ),
        (
            "`npm install --save-exact @redocly/cli@2.89.0`",
            "`npm install --save-exact @redocly/cli@2.89.1`",
            "install version 2.89.1 is not the pin of redocly",
        ),
        (
            "`npm install --save-exact @redocly/cli@2.89.0`",
            "`npm install --save-exact @redocly/cli@6.17.1`",
            "install version 6.17.1 is not the pin of redocly",
        ),
        (
            "`npm install --save-exact @stoplight/spectral-cli@6.17.1`",
            "`npm install @stoplight/spectral-cli@6.17.1`",
            "install command 'npm install @stoplight/spectral-cli@6.17.1' is not recorded",
        ),
        (
            "`docker pull stoplight/spectral:6.17.1`",
            "`docker pull stoplight/spectral:6.17.0`",
            "install command 'docker pull stoplight/spectral:6.17.0' is not recorded",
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
        "quote-from-another-cell-of-the-run",
        "flipped-mark",
        "changed-install-version",
        "install-version-of-another-tool",
        "changed-install-command",
        "changed-image-tag",
        "tool-with-no-run",
    ],
)
def test_the_comparison_fails_when_a_row_differs_from_the_report(
    stacks_text, report_text, old, new, expected
):
    assert old in stacks_text, old
    found = mismatches(stacks_text.replace(old, new, 1), report_text)
    assert any(expected in line for line in found), found
