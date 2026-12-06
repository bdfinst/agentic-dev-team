"""Fixture module for the test-shape audit: how markdown text, markdown
paths, and parsed data flow through names, calls, loops, and unpacking."""

import io
import json
import re
from pathlib import Path

import yaml

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")
DOC_PATH = "docs/guide.md"
DOCS_DIR = Path("docs")
BLANKS = re.compile(r"\s+")


def test_yaml_safe_load_field_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    fm = yaml.safe_load(text.split("---")[1])
    assert "allowed-tools" in fm


def test_json_load_key_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    data = json.load(io.StringIO(text))
    assert "key" in data


def test_yaml_safe_load_all_document_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    documents = list(yaml.safe_load_all(text))
    assert "key" in documents


def test_phrase_is_in_text_read_through_a_wrapped_path_name():
    text = Path(DOC_PATH).read_text(encoding="utf-8")
    assert "phrase" in text


def test_phrase_is_in_text_read_through_a_joined_path_name():
    for name in ("guide.md", "other.md"):
        text = (DOCS_DIR / name).read_text(encoding="utf-8")
        assert "phrase" in text


def test_every_line_assert_is_a_presence_check():
    text = SKILL_MD.read_text(encoding="utf-8")
    for line in text.splitlines():
        assert "phrase" in line


def test_unpacked_body_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    _, body = text.split("---", 1)
    assert "phrase" in body


def test_starred_unpacking_binds_every_name():
    text = SKILL_MD.read_text(encoding="utf-8")
    head, *rest = text.split("---")
    assert "phrase" in head
    assert "other" in rest


def lint(text):
    return ["bad heading"] if text.startswith("#") else []


def validate(text):
    return {"errors": lint(text)}


def test_linter_result_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    errors = lint(text)
    assert "bad" not in errors


def test_validator_result_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "bad" not in validate(text)


def test_stripped_lowercased_text_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text.strip().lower()


def test_replaced_and_trimmed_text_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    trimmed = text.replace("\r", "").removeprefix("---")
    assert "phrase" in trimmed


def test_joined_lines_contain_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in "\n".join(text.splitlines())


def test_partitioned_text_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    _, _, tail = text.partition("---")
    assert "phrase" in tail


def _section(text, start, end):
    return text[text.index(start) : text.index(end)]


def _checked_section(text):
    return lint(_section(text, "# A", "# B"))


def _intro_section():
    return _section(SKILL_MD.read_text(encoding="utf-8"), "# A", "# B")


def test_slicing_helper_result_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in _section(text, "# A", "# B")


def test_no_arg_helper_that_reads_markdown_contains_phrase():
    assert "phrase" in _intro_section()


def test_helper_that_returns_a_linter_result_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "bad" not in _checked_section(text)


def _flat(text):
    return re.sub(r"\s+", " ", text)


def _first_heading(text):
    found = re.search(r"^# (.*)$", text, re.MULTILINE)
    return found.group(1)


def _non_blank_lines(text):
    out = []
    for line in text.splitlines():
        if line.strip():
            out.append(line)
    return "\n".join(out)


def _offending_lines(text):
    found = []
    for line in text.splitlines():
        if "bad" in line:
            found.append(line)
    return found


def _report(text):
    out = []
    for line in text.splitlines():
        out.append(f"bad: {line}")
    return "\n".join(out)


_INTRO = _section(SKILL_MD.read_text(encoding="utf-8"), "# A", "# B")
_FULL = _intro_section()
_ERRORS = lint(SKILL_MD.read_text(encoding="utf-8"))


def test_collapsed_whitespace_text_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in _flat(text)


def test_compiled_pattern_sub_result_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in BLANKS.sub(" ", text)


def test_match_group_helper_result_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in _first_heading(text)


def test_findall_result_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in re.findall(r"\w+", text)


def test_finditer_match_group_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    for match in re.finditer(r"\w+", text):
        assert "phrase" in match.group(0)


def test_joined_text_list_helper_contains_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in _non_blank_lines(text)


def test_module_constant_from_a_transform_call_contains_phrase():
    assert "phrase" in _INTRO


def test_module_constant_from_a_loader_call_contains_phrase():
    assert "phrase" in _FULL


def test_list_of_offending_lines_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "bad" not in _offending_lines(text)


def test_joined_list_of_built_messages_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "bad" not in _report(text)


def test_module_constant_from_a_linter_call_has_no_error_phrase():
    assert "bad" not in _ERRORS
