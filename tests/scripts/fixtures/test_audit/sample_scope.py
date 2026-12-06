"""Fixture module for the test-shape audit: a name is markdown text, a match, a
list, or a path only when every binding of it is, a path rooted at a fixture is
not committed markdown, a text list is unsound once it escapes, and a regex
presence check needs a regex receiver."""

import re
from pathlib import Path

SKILL_MD = Path("plugins/dev-team/skills/plan/SKILL.md")
DOC = Path("docs/guide.md")
PATTERN = re.compile(r"\w+")
LINES = []
for _line in SKILL_MD.read_text(encoding="utf-8").splitlines():
    if _line.strip():
        LINES.append(_line)


class Checker:
    def search(self, text):
        return text

    def match(self, text):
        return text


checker = Checker()


def lint(text):
    return ["bad heading"] if text.startswith("#") else []


def build(*args):
    return args


def fill(items):
    items.append(build())


# --- every binding of a match, list, or path name must be derived ----------


def test_match_over_text_that_was_rebound_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    text = lint(text)
    found = re.search(r"\w+", text)
    assert "bad" not in found.group(0)


def test_module_list_joined_contains_phrase():
    assert "phrase" in "\n".join(LINES)


def test_module_list_rebound_to_a_lint_result_has_no_error_phrase():
    LINES = lint(SKILL_MD.read_text(encoding="utf-8"))
    assert "bad" not in "\n".join(LINES)


def test_module_list_shadowed_by_a_parameter_has_no_error_phrase(LINES):
    assert "bad" not in "\n".join(LINES)


def test_local_empty_list_shadowing_the_module_list_contains_phrase():
    LINES = []
    assert "phrase" in "\n".join(LINES)


def test_module_path_read_contains_phrase():
    assert "phrase" in DOC.read_text(encoding="utf-8")


def test_module_path_rebound_to_a_build_result_has_no_error_phrase():
    DOC = build()
    assert "bad" not in DOC.read_text(encoding="utf-8")


def test_module_path_shadowed_by_a_parameter_has_no_error_phrase(DOC):
    assert "bad" not in DOC.read_text(encoding="utf-8")


def test_module_pattern_shadowed_by_a_parameter_has_no_error_phrase(PATTERN):
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "bad" not in PATTERN.sub(" ", text)


# --- a walrus, with, or except target is a binding ------------------------


def test_walrus_rebinding_to_a_lint_result_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    if text := lint(text):
        assert "bad" not in text


def test_with_target_rebinding_the_text_name_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text
    with open("other.log") as text:
        assert "bad" not in text


def test_except_target_rebinding_the_text_name_has_no_error_phrase():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text
    try:
        build()
    except ValueError as text:
        print(text)
    assert "bad" not in text


# --- a text list is unsound once it escapes -------------------------------


def test_list_of_lines_joined_contains_phrase():
    out = []
    for line in SKILL_MD.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(line)
    assert "phrase" in "\n".join(out)


def test_aliased_list_that_gets_a_built_item_has_no_error_phrase():
    out = []
    for line in SKILL_MD.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(line)
    alias = out
    alias.append(build())
    assert "bad" not in "\n".join(out)


def test_list_passed_to_a_call_has_no_error_phrase():
    out = []
    for line in SKILL_MD.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(line)
    fill(out)
    assert "bad" not in "\n".join(out)


def test_list_appended_to_from_a_nested_function_has_no_error_phrase():
    out = []
    for line in SKILL_MD.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(line)

    def add_built_item():
        out.append(build())

    add_built_item()
    assert "bad" not in "\n".join(out)


# --- a path rooted at a fixture is not committed markdown -----------------


def test_markdown_written_under_tmp_path_and_read_back(tmp_path):
    out = tmp_path / "skills.md"
    build(out)
    assert "x" in out.read_text(encoding="utf-8")


def test_markdown_read_inline_from_under_tmp_path(tmp_path):
    assert "x" in (tmp_path / "skills.md").read_text(encoding="utf-8")


def test_markdown_written_under_a_tmp_path_factory_directory(tmp_path_factory):
    out = tmp_path_factory.mktemp("docs") / "skills.md"
    build(out)
    assert "x" in out.read_text(encoding="utf-8")


def test_markdown_read_through_a_path_constructor_of_another_fixture(workspace):
    assert "x" in Path(workspace, "skills.md").read_text(encoding="utf-8")


def test_markdown_read_under_a_subdirectory_alias_of_tmp_path(tmp_path):
    docs = tmp_path / "docs"
    skill_dir = docs / "skill"
    build(skill_dir)
    assert "x" in (skill_dir / "SKILL.md").read_text(encoding="utf-8")


def test_committed_markdown_read_under_an_alias_also_bound_to_a_committed_path_contains_phrase(
    tmp_path,
):
    docs = tmp_path / "docs"
    build(docs)
    docs = Path("docs")
    assert "phrase" in (docs / "SKILL.md").read_text(encoding="utf-8")


def test_committed_markdown_read_beside_an_unrelated_fixture_contains_phrase(capsys):
    text = SKILL_MD.read_text(encoding="utf-8")
    assert "phrase" in text


def test_committed_markdown_path_with_a_fixture_in_the_middle_contains_phrase(skill):
    text = (Path("skills") / skill / "SKILL.md").read_text(encoding="utf-8")
    assert "phrase" in text


# --- a regex presence check needs a regex receiver ------------------------


def test_regex_search_of_text_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert re.search(r"\w+", text)


def test_regex_search_with_keyword_arguments_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert re.search(pattern=r"\w+", string=text)


def test_compiled_pattern_search_of_text_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert PATTERN.search(text)


def test_search_method_of_a_checker_object_on_text_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert checker.search(text)


def test_match_method_of_a_checker_object_on_text_with_a_keyword_is_present():
    text = SKILL_MD.read_text(encoding="utf-8")
    assert checker.match(text=text)
