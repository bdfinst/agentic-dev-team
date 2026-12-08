"""`table_rows` parses the first markdown table of a section into row dicts."""

from __future__ import annotations

import pytest
from skill_doc_helpers import table_rows

WELL_FORMED = """\
Intro text.

| Name | Value |
| --- | --- |
| alpha | 1 |
| beta  | 2 |

| Other | Table |
| --- | --- |
| ignored | row |
"""


def test_well_formed_table_yields_one_dict_per_data_row():
    assert table_rows(WELL_FORMED) == [
        {"Name": "alpha", "Value": "1"},
        {"Name": "beta", "Value": "2"},
    ]


def test_text_without_a_table_yields_no_rows():
    assert table_rows("No table here.\n") == []


def test_row_with_too_few_cells_raises_naming_the_row():
    text = "| A | B |\n| --- | --- |\n| 1 | 2 |\n| only-one |\n"
    with pytest.raises(ValueError, match=r"row 2: expected 2 cells, got 1"):
        table_rows(text)


def test_row_with_too_many_cells_raises_naming_the_row():
    text = "| A | B |\n| --- | --- |\n| 1 | 2 | 3 |\n"
    with pytest.raises(ValueError, match=r"row 1: expected 2 cells, got 3"):
        table_rows(text)


def test_escaped_pipe_stays_inside_its_cell():
    text = "| Command | Result |\n| --- | --- |\n| `a \\| b` | ok |\n"
    assert table_rows(text) == [{"Command": "`a | b`", "Result": "ok"}]
