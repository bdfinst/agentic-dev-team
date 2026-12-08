"""The Microcks runtime spike report carries evidence on every row."""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

REPORT = REPO_ROOT / "docs/spikes/microcks-runtime-spike.md"
REQUIRED_COLUMNS = ("Command", "Exit code", "Observed result", "Verified")
VERIFIED_VALUE = "yes"
VERSION_LINE = re.compile(r"^Microcks version run: (\d+\.\d+\.\d+)$", re.MULTILINE)
IMAGE_TAG = re.compile(r"microcks-uber:([\w.-]+)")
# A cell boundary is a pipe that is not escaped.
CELL_SPLIT = re.compile(r"(?<!\\)\|")


def table_rows(markdown: str) -> list[dict[str, str]]:
    """Parse the first markdown table into one dict per data row."""
    lines = [ln.strip() for ln in markdown.splitlines()]
    start = next(i for i, ln in enumerate(lines) if ln.startswith("|"))
    block = []
    for ln in lines[start:]:
        if not ln.startswith("|"):
            break
        block.append([c.strip() for c in CELL_SPLIT.split(ln.strip("|"))])
    header, _separator, *body = block
    return [dict(zip(header, cells, strict=True)) for cells in body]


def row_defects(row: dict[str, str]) -> list[str]:
    """Name each required field a row lacks or fails."""
    defects = [col for col in REQUIRED_COLUMNS if not row.get(col)]
    exit_code = row.get("Exit code", "")
    if exit_code and not exit_code.isdigit():
        defects.append("Exit code (not an integer)")
    if row.get("Verified") and row["Verified"] != VERIFIED_VALUE:
        defects.append("Verified (not yes)")
    return defects


def report_defects(markdown: str) -> list[str]:
    """Name every row of the report that lacks evidence."""
    return [
        f"{row.get('Question', '?')}: missing {d}"
        for row in table_rows(markdown)
        for d in row_defects(row)
    ]


def test_every_report_row_carries_evidence():
    assert report_defects(REPORT.read_text()) == []


def test_every_image_tag_in_the_report_matches_the_version_run():
    text = REPORT.read_text()
    version = VERSION_LINE.search(text).group(1)
    tags = {t.removesuffix("-native") for t in IMAGE_TAG.findall(text)}
    assert tags == {version}


def test_report_has_rows():
    assert len(table_rows(REPORT.read_text())) > 0


def test_checker_rejects_a_row_without_an_exit_code():
    table = (
        "| Question | Command | Exit code | Observed result | Verified |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Does X work? | `run x` |  | HTTP 201 | yes |\n"
    )
    assert report_defects(table) == ["Does X work?: missing Exit code"]


def test_checker_rejects_a_row_that_is_not_verified():
    table = (
        "| Question | Command | Exit code | Observed result | Verified |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| Does X work? | `run x` | 0 | HTTP 201 | no |\n"
    )
    assert report_defects(table) == ["Does X work?: missing Verified (not yes)"]
