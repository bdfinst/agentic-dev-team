"""`table_rows` parses the first markdown table of a section into row dicts."""

from __future__ import annotations

import pytest
from skill_doc_helpers import all_fenced_blocks, fenced_blocks, table_rows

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


def test_empty_cell_stays_an_empty_string():
    text = "| A | B |\n| --- | --- |\n| 1 |  |\n"
    assert table_rows(text) == [{"A": "1", "B": ""}]


def test_header_with_a_separator_and_no_data_rows_yields_no_rows():
    assert table_rows("| A | B |\n| --- | --- |\n") == []


def test_table_with_no_separator_row_raises():
    text = "| A | B |\n| 1 | 2 |\n| 3 | 4 |\n"
    with pytest.raises(ValueError, match="no separator row"):
        table_rows(text)


@pytest.mark.parametrize(
    "separator", ["| --- | --- |", "| :--- | ---: |", "|:-:|:-:|"], ids=str
)
def test_alignment_colons_still_count_as_a_separator(separator):
    text = f"| A | B |\n{separator}\n| 1 | 2 |\n"
    assert table_rows(text) == [{"A": "1", "B": "2"}]


ALL_FENCE_CASES = [
    pytest.param("```bash\na\n```\n", ["a"], id="backticks with a tag"),
    pytest.param("```\na\n```\n", ["a"], id="untagged backticks"),
    pytest.param("   ```\na\n   ```\n", ["a"], id="indented three spaces"),
    pytest.param("    ```\na\n    ```\n", [], id="indented four spaces is code"),
    pytest.param("~~~text\na\n~~~\n", ["a"], id="tilde fence"),
    pytest.param("~~~\na\n```\nb\n~~~\n", ["a\n```\nb"], id="tilde ignores backticks"),
    pytest.param(
        "````\n```\nnested\n```\n````\n", ["```\nnested\n```"], id="four backticks"
    ),
    pytest.param("```\na\n", [], id="unclosed block yields nothing"),
    pytest.param("```a\nx\n```\n~~~b\ny\n~~~\n", ["x", "y"], id="two blocks in order"),
]


@pytest.mark.parametrize(("text", "expected"), ALL_FENCE_CASES)
def test_all_fenced_blocks_returns_every_block_whatever_its_tag(text, expected):
    assert all_fenced_blocks(text) == expected


def test_fenced_blocks_still_filters_by_the_first_info_word():
    text = "```pin extra\na\n```\n```other\nb\n```\n```\nc\n```\n"
    assert fenced_blocks(text, "pin") == ["a"]
