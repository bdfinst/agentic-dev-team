"""The Microcks runtime spike report is fully populated and names one version."""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

REPORT = REPO_ROOT / "docs/spikes/microcks-runtime-spike.md"
RESULTS_HEADING = "## Results"
REQUIRED_COLUMNS = ("Command", "Exit code", "Observed result", "Verified")
VERIFIED_VALUE = "yes"
VERSION_LINE = re.compile(r"^Microcks version run: (\d+\.\d+\.\d+)$", re.MULTILINE)
IMAGE_REF = re.compile(r"(microcks-uber(?:-async-minion)?):([\w.-]+)")
# A cell boundary is a pipe that is not escaped.
CELL_SPLIT = re.compile(r"(?<!\\)\|")
INTEGER = re.compile(r"[0-9]+")

HEADER = ("#", "Question", "Command", "Exit code", "Observed result", "Verified")
VALID_ROW = {
    "#": "1",
    "Question": "Does X work?",
    "Command": "`run x`",
    "Exit code": "0",
    "Observed result": "HTTP 201",
    "Verified": "yes",
}


def split_cells(line: str) -> list[str]:
    return [
        c.strip() for c in CELL_SPLIT.split(line.removeprefix("|").removesuffix("|"))
    ]


def results_block(markdown: str) -> list[str]:
    """Return the table lines under `## Results`, or [] when there is none."""
    lines = [ln.strip() for ln in markdown.splitlines()]
    if RESULTS_HEADING not in lines:
        return []
    section = []
    for ln in lines[lines.index(RESULTS_HEADING) + 1 :]:
        if ln.startswith("## "):
            break
        section.append(ln)
    start = next((i for i, ln in enumerate(section) if ln.startswith("|")), None)
    if start is None:
        return []
    block = []
    for ln in section[start:]:
        if not ln.startswith("|"):
            break
        block.append(ln)
    return block


def parse_results(markdown: str) -> tuple[list[tuple[int, dict[str, str]]], list[str]]:
    """Return the numbered data rows of the Results table and structural defects."""
    block = results_block(markdown)
    if len(block) < 2:
        return [], ["Results table missing"]
    header = split_cells(block[0])
    defects = [f"{col} column missing" for col in REQUIRED_COLUMNS if col not in header]
    rows = []
    for number, line in enumerate(block[2:], start=1):
        cells = split_cells(line)
        if len(cells) != len(header):
            defects.append(
                f"row {number}: expected {len(header)} cells, got {len(cells)}"
            )
            continue
        rows.append((number, dict(zip(header, cells, strict=True))))
    return rows, defects


def row_defects(row: dict[str, str]) -> list[str]:
    """Name each required field a row lacks or fails."""
    defects = [
        f"{col} missing" for col in REQUIRED_COLUMNS if col in row and not row[col]
    ]
    exit_code = row.get("Exit code")
    if exit_code and not INTEGER.fullmatch(exit_code):
        defects.append("Exit code not an integer")
    if row.get("Verified") and row["Verified"] != VERIFIED_VALUE:
        defects.append("Verified not yes")
    return defects


def report_defects(markdown: str) -> list[str]:
    """Name every structural problem and every row that lacks evidence."""
    rows, defects = parse_results(markdown)
    return defects + [
        f"row {number}: {d}" for number, row in rows for d in row_defects(row)
    ]


def version_defects(text: str) -> list[str]:
    """Name each image tag that differs from the version the report says it ran."""
    found = VERSION_LINE.search(text)
    if found is None:
        return ["version line missing"]
    version = found.group(1)
    refs = IMAGE_REF.findall(text)
    if not refs:
        return ["no image tag found"]
    return [
        f"{image}:{tag} does not match version {version}"
        for image, tag in refs
        if tag.removesuffix("-native") != version
    ]


def table(rows: list[dict[str, str]], header: tuple[str, ...] = HEADER) -> str:
    lines = [
        "## Results",
        "",
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines += ["| " + " | ".join(r.get(col, "") for col in header) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def test_report_results_table_is_fully_populated():
    markdown = REPORT.read_text()
    assert report_defects(markdown) == []
    rows, _ = parse_results(markdown)
    assert rows


def test_every_image_tag_in_the_report_matches_the_version_run():
    assert version_defects(REPORT.read_text()) == []


ROW_CASES = [
    pytest.param({}, [], id="valid row"),
    pytest.param(
        {"Command": "`curl a \\| b`", "Observed result": "a \\| b"},
        [],
        id="escaped pipe stays inside its cell",
    ),
    pytest.param({"Command": ""}, ["row 1: Command missing"], id="empty command"),
    pytest.param({"Exit code": ""}, ["row 1: Exit code missing"], id="empty exit code"),
    pytest.param(
        {"Exit code": "two"}, ["row 1: Exit code not an integer"], id="word exit code"
    ),
    pytest.param(
        {"Exit code": "-1"},
        ["row 1: Exit code not an integer"],
        id="negative exit code",
    ),
    pytest.param(
        {"Observed result": ""}, ["row 1: Observed result missing"], id="empty observed"
    ),
    pytest.param({"Verified": "no"}, ["row 1: Verified not yes"], id="verified no"),
    pytest.param({"Verified": ""}, ["row 1: Verified missing"], id="verified empty"),
]


@pytest.mark.parametrize(("overrides", "expected"), ROW_CASES)
def test_checker_reports_each_row_defect(overrides, expected):
    assert report_defects(table([{**VALID_ROW, **overrides}])) == expected


@pytest.mark.parametrize("column", REQUIRED_COLUMNS)
def test_checker_reports_a_missing_required_column(column):
    header = tuple(c for c in HEADER if c != column)
    assert report_defects(table([VALID_ROW], header)) == [f"{column} column missing"]


def test_checker_reports_a_row_with_the_wrong_cell_count():
    markdown = table([VALID_ROW]) + "| 2 | Does Y work? | `run y` | 0 | HTTP 200 |\n"
    assert report_defects(markdown) == ["row 2: expected 6 cells, got 5"]


def test_checker_reports_a_missing_results_table():
    assert report_defects("## Results\n\nNo table here.\n") == ["Results table missing"]


def test_checker_ignores_a_table_outside_the_results_section():
    other = "## Other\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\n"
    assert report_defects(other) == ["Results table missing"]
    assert report_defects(other + table([VALID_ROW])) == []


def test_checker_stops_reading_at_the_next_heading():
    markdown = table([VALID_ROW]) + "\n## After\n\n| Command |\n| --- |\n| |\n"
    assert report_defects(markdown) == []


VERSION = "Microcks version run: 1.16.0\n"
VERSION_CASES = [
    pytest.param(
        VERSION + "microcks-uber:1.16.0 microcks-uber:1.16.0-native "
        "microcks-uber-async-minion:1.16.0",
        [],
        id="all tags match",
    ),
    pytest.param(
        VERSION + "microcks-uber:1.16.0 microcks-uber-async-minion:1.15.0",
        ["microcks-uber-async-minion:1.15.0 does not match version 1.16.0"],
        id="minion tag differs",
    ),
    pytest.param(
        VERSION + "microcks-uber:1.15.0",
        ["microcks-uber:1.15.0 does not match version 1.16.0"],
        id="uber tag differs",
    ),
    pytest.param(
        VERSION + "microcks-uber:1.15.0-native",
        ["microcks-uber:1.15.0-native does not match version 1.16.0"],
        id="native tag differs",
    ),
    pytest.param(
        "microcks-uber:1.16.0", ["version line missing"], id="no version line"
    ),
    pytest.param(VERSION + "no images here", ["no image tag found"], id="no image tag"),
]


@pytest.mark.parametrize(("text", "expected"), VERSION_CASES)
def test_version_checker_reports_each_mismatch(text, expected):
    assert version_defects(text) == expected
