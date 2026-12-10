"""The REST contract tools spike report is fully populated and records each tool's pin."""

from __future__ import annotations

import pytest
from skill_doc_helpers import table_rows

from _repo_root import REPO_ROOT

SPIKE_DIR = REPO_ROOT / "docs/spikes/rest-contract-tools-spike"
REPORT = REPO_ROOT / "docs/spikes/rest-contract-tools-spike.md"
RESULTS_HEADING = "## Results"
PINS_HEADING = "## Pins"

ROW_COLUMNS = (
    "Row id",
    "Test type",
    "Stack",
    "Tool",
    "Command",
    "Version",
    "Output excerpt",
    "Clean result",
    "Defect result",
    "State",
)
CHECKED = "checked"
NOT_CHECKED = "not checked"
ALTERNATIVE_MARKER = "Alternative: "
NODE_STACK = "node"
NODE_ROW_IDS = (
    "node-lint-spectral",
    "node-diff-oasdiff",
    "node-conformance-schemathesis",
    "node-fuzz-schemathesis",
    "node-consumer-request-prism",
    "node-consumer-tolerance-prism",
)
FIXTURE_FILES = (
    "openapi.yaml",
    "openapi-additive.yaml",
    "openapi-defect.yaml",
    "stub_provider.py",
    "tolerant_client.mjs",
)


def section_rows(markdown: str, heading: str) -> list[dict[str, str]]:
    """Rows of the first table under `heading`; [] when the section or table is absent."""
    lines = markdown.splitlines()
    if heading not in [ln.strip() for ln in lines]:
        return []
    section: list[str] = []
    for ln in lines[[ln.strip() for ln in lines].index(heading) + 1 :]:
        if ln.startswith("## "):
            break
        section.append(ln)
    return table_rows("\n".join(section))


def row_defects(
    row: dict[str, str], pins: dict[str, str], tools: set[str]
) -> list[str]:
    """Name each field a row lacks, each pin it breaks, and each state rule it fails."""
    defects = [f"{col} missing" for col in ROW_COLUMNS if not row.get(col)]
    tool, version = row.get("Tool", ""), row.get("Version", "")
    if tool and tool not in pins:
        defects.append(f"{tool} has no pin")
    elif tool and version and version != pins[tool]:
        defects.append(f"version {version} does not equal pin {pins[tool]}")
    state = row.get("State", "")
    if state == CHECKED:
        if not row.get("Clean result", "").startswith("pass"):
            defects.append("checked row: clean result does not pass")
        if not row.get("Defect result", "").startswith("fail"):
            defects.append("checked row: defect result does not fail")
    elif state == NOT_CHECKED:
        alternative = row.get("Output excerpt", "").partition(ALTERNATIVE_MARKER)[2]
        if not any(alternative.startswith(name) for name in tools):
            defects.append("not checked row names no alternative tool")
    elif state:
        defects.append(f"state {state!r} is not {CHECKED!r} or {NOT_CHECKED!r}")
    return defects


def report_defects(markdown: str) -> list[str]:
    """Name every structural problem, every row defect, and every missing Node row."""
    try:
        pins = {r["Tool"]: r["Pin"] for r in section_rows(markdown, PINS_HEADING)}
        rows = section_rows(markdown, RESULTS_HEADING)
    except (KeyError, ValueError) as err:
        return [f"table malformed: {err}"]
    if not pins:
        return ["Pins table missing"]
    if not rows:
        return ["Results table missing"]
    defects = [f"{tool}: pin missing" for tool, pin in pins.items() if not pin]
    for number, row in enumerate(rows, start=1):
        label = row.get("Row id") or f"row {number}"
        defects += [f"{label}: {d}" for d in row_defects(row, pins, set(pins))]
    by_id = {row.get("Row id"): row for row in rows}
    for row_id in NODE_ROW_IDS:
        if row_id not in by_id:
            defects.append(f"{row_id}: row missing")
        elif by_id[row_id].get("Stack") != NODE_STACK:
            defects.append(f"{row_id}: stack is not {NODE_STACK}")
    return defects


def results_table(rows: list[dict[str, str]]) -> str:
    lines = [RESULTS_HEADING, "", "| " + " | ".join(ROW_COLUMNS) + " |"]
    lines.append("| " + " | ".join("---" for _ in ROW_COLUMNS) + " |")
    lines += ["| " + " | ".join(r.get(c, "") for c in ROW_COLUMNS) + " |" for r in rows]
    return "\n".join(lines) + "\n"


PINS_TABLE = f"""{PINS_HEADING}

| Tool | Pin | Installed with |
| --- | --- | --- |
| spectral | 1.0.0 | npm |
| oasdiff | 2.0.0 | go |
"""
VALID_ROW = {
    "Row id": "node-lint-spectral",
    "Test type": "spec lint",
    "Stack": NODE_STACK,
    "Tool": "spectral",
    "Command": "`spectral lint x.yaml`",
    "Version": "1.0.0",
    "Output excerpt": "`No results`",
    "Clean result": "pass (exit 0)",
    "Defect result": "fail (exit 1)",
    "State": CHECKED,
}


def synthetic_report(*overrides: dict[str, str], keep_node_rows: bool = False) -> str:
    """A report of one valid row plus overrides; `keep_node_rows` fills in the rest."""
    rows = [{**VALID_ROW, **o} for o in overrides] or [VALID_ROW]
    if keep_node_rows:
        rows += [
            {**VALID_ROW, "Row id": row_id}
            for row_id in NODE_ROW_IDS
            if row_id not in {r["Row id"] for r in rows}
        ]
    return PINS_TABLE + "\n" + results_table(rows)


def node_defects(report: str) -> list[str]:
    """Defects of `report` other than the Node rows a one-row fixture lacks."""
    return [d for d in report_defects(report) if not d.endswith(": row missing")]


def test_report_is_fully_populated():
    markdown = REPORT.read_text(encoding="utf-8")
    assert report_defects(markdown) == []
    assert section_rows(markdown, RESULTS_HEADING)


@pytest.mark.parametrize("name", FIXTURE_FILES)
def test_spike_fixture_exists_and_is_not_empty(name):
    assert (SPIKE_DIR / name).stat().st_size > 0


@pytest.mark.parametrize("column", ROW_COLUMNS)
def test_checker_reports_an_empty_field_in_each_column(column):
    label = "row 1" if column == "Row id" else VALID_ROW["Row id"]
    assert f"{label}: {column} missing" in node_defects(synthetic_report({column: ""}))


def test_checker_passes_a_valid_row():
    assert node_defects(synthetic_report()) == []


def test_checker_reports_a_version_that_differs_from_the_pin():
    assert node_defects(synthetic_report({"Version": "1.0.1"})) == [
        "node-lint-spectral: version 1.0.1 does not equal pin 1.0.0"
    ]


def test_checker_reports_a_tool_with_no_pin():
    assert node_defects(synthetic_report({"Tool": "mystery"})) == [
        "node-lint-spectral: mystery has no pin"
    ]


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        pytest.param(
            {"Clean result": "fail (exit 1)"},
            "checked row: clean result does not pass",
            id="clean does not pass",
        ),
        pytest.param(
            {"Defect result": "not detected (exit 0)"},
            "checked row: defect result does not fail",
            id="defect not caught",
        ),
        pytest.param(
            {"State": "unverified"},
            "state 'unverified' is not 'checked' or 'not checked'",
            id="unknown state",
        ),
    ],
)
def test_checker_reports_each_state_rule(override, expected):
    assert node_defects(synthetic_report(override)) == [
        f"node-lint-spectral: {expected}"
    ]


def test_checker_requires_a_not_checked_row_to_name_an_alternative():
    bare = synthetic_report({"State": NOT_CHECKED, "Output excerpt": "`boom`"})
    named = synthetic_report(
        {"State": NOT_CHECKED, "Output excerpt": "`boom`. Alternative: oasdiff"}
    )
    assert node_defects(bare) == [
        "node-lint-spectral: not checked row names no alternative tool"
    ]
    assert node_defects(named) == []


def test_checker_reports_each_missing_node_row():
    report = synthetic_report(keep_node_rows=True)
    assert report_defects(report) == []
    dropped = report.replace("node-fuzz-schemathesis", "other-fuzz-schemathesis")
    assert report_defects(dropped) == ["node-fuzz-schemathesis: row missing"]


def test_checker_reports_a_node_row_with_another_stack():
    report = synthetic_report({"Stack": "java"})
    assert "node-lint-spectral: stack is not node" in report_defects(report)


def test_checker_reports_a_row_with_the_wrong_cell_count():
    report = synthetic_report() + "| extra | row |\n"
    assert report_defects(report) == [
        "table malformed: row 2: expected 10 cells, got 2"
    ]


def test_checker_reports_a_missing_results_table():
    assert report_defects(PINS_TABLE + "\n## Results\n\nNone.\n") == [
        "Results table missing"
    ]


def test_checker_reports_a_missing_pins_table():
    assert report_defects(results_table([VALID_ROW])) == ["Pins table missing"]


def test_real_report_fails_when_a_results_field_is_emptied():
    markdown = REPORT.read_text(encoding="utf-8")
    head, results = markdown.split(RESULTS_HEADING, 1)
    rows = section_rows(markdown, RESULTS_HEADING)
    mutated = (
        head + RESULTS_HEADING + results.replace(f"| {rows[0]['Version']} |", "|  |", 1)
    )
    assert mutated != markdown
    assert f"{rows[0]['Row id']}: Version missing" in report_defects(mutated)


def test_checker_reports_an_empty_pin():
    report = synthetic_report().replace("| spectral | 1.0.0 |", "| spectral |  |")
    assert "spectral: pin missing" in report_defects(report)
