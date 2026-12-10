"""Tests for scripts/test_audit.py: classify tests by the shape of their asserts.

Most tests run the audit as a subprocess over a fixture module under
tests/scripts/fixtures/test_audit/ (named sample_*.py so pytest never
collects them) and read the JSON report from stdout. Tests that need a temp
git repo as REPO_ROOT, or a different default scope, call the audit in
process.
"""

from __future__ import annotations

import dataclasses
import functools
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from _audit_git_repo import clean_env, git, init_repo, load_audit_module

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "scripts" / "test_audit.py"
FIXTURES = REPO_ROOT / "tests" / "scripts" / "fixtures" / "test_audit"
SUBPROCESS_TIMEOUT_SECONDS = 60

PROSE_FIXTURE = str(FIXTURES / "sample_prose.py")
HELPER_FIXTURE = str(FIXTURES / "sample_helper.py")
NEAR_MISS_FIXTURE = str(FIXTURES / "sample_near_miss.py")
PROSE_NEAR_MISS_FIXTURE = str(FIXTURES / "sample_prose_near_miss.py")
TRIVIAL_FIXTURE = str(FIXTURES / "sample_trivial.py")
MARKED_FIXTURE = str(FIXTURES / "sample_marked.py")
TAINT_FIXTURE = str(FIXTURES / "sample_taint.py")
SCOPE_FIXTURE = str(FIXTURES / "sample_scope.py")
DISCOVERY_FIXTURE = str(FIXTURES / "sample_discovery.py")
REPEATED_GLOB = str(FIXTURES / "rep_*" / "sample_rep.py")
REPEATED_NAME = "test_phrase_is_in_skill_text"


audit = load_audit_module()


EMPTY_ALLOWLIST: list[str] = []


@pytest.fixture(scope="session", autouse=True)
def empty_allowlist(tmp_path_factory):
    """Every run below reads an empty allowlist; only the shipped-file test reads the real one."""
    path = tmp_path_factory.mktemp("allowlist") / "allowlist.json"
    path.write_text(json.dumps({"entries": []}), encoding="utf-8")
    EMPTY_ALLOWLIST[:] = [str(path)]


def audit_args(*args: str) -> list[str]:
    """`args` after the empty allowlist, so an explicit `--allowlist` still wins."""
    return ["--allowlist", EMPTY_ALLOWLIST[0], *args]


def audit_run(*args: str) -> str:
    return audit.run(audit_args(*args))


def run_audit(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *audit_args(*args)],
        check=False,
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
    )


def audited_tests(*args: str) -> list[dict]:
    result = run_audit(*args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["tests"]


def shapes_by_name(*args: str) -> dict[str, str]:
    return {t["name"]: t["class"] for t in audited_tests(*args)}


@functools.cache
def fixture_rows(glob_pattern: str) -> tuple[dict, ...]:
    """The audit of a fixture file or glob, run once per test session."""
    return tuple(audited_tests("--glob", glob_pattern))


def fixture_shapes(glob_pattern: str) -> dict[str, str]:
    return {row["name"]: row["class"] for row in fixture_rows(glob_pattern)}


def write_tests(directory: Path, name: str, source: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(source, encoding="utf-8")
    return path


# --- classification of prose pins -------------------------------------------

PROSE_PIN_NAMES = [
    "test_phrase_is_in_skill_text",
    "test_phrase_is_not_in_skill_text",
    "test_formatted_name_is_in_skill_text",
    "test_phrase_matches_regex_in_skill_text",
    "test_phrase_is_absent_by_negated_regex_search",
    "test_both_phrases_are_in_skill_text",
    "test_regex_match_is_not_none",
]


@pytest.mark.parametrize("test_name", PROSE_PIN_NAMES)
def test_presence_check_on_directly_read_markdown_is_a_prose_pin(test_name):
    assert fixture_shapes(PROSE_FIXTURE)[test_name] == "prose-pin"


def test_count_prints_the_number_of_audited_tests():
    # sample_prose.py holds exactly the tests named in PROSE_PIN_NAMES.
    result = run_audit("--glob", PROSE_FIXTURE, "--count")
    assert result.stdout == f"{len(PROSE_PIN_NAMES)}\n"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_phrase_is_in_text_from_helper",
        "test_phrase_is_in_text_from_renamed_helper",
        "test_phrase_is_in_text_from_fixture",
    ],
)
def test_presence_check_on_text_from_a_loader_helper_is_a_prose_pin(test_name):
    assert fixture_shapes(HELPER_FIXTURE)[test_name] == "prose-pin"


def test_one_parsed_field_assert_makes_the_test_a_behavior_test():
    assert fixture_shapes(NEAR_MISS_FIXTURE) == {
        "test_name_label_is_in_text": "prose-pin",
        "test_parsed_frontmatter_name_equals_plan": "behavior",
    }


@pytest.mark.parametrize(
    "test_name",
    [
        "test_phrase_is_in_text_with_an_assert_helper_call",
        "test_phrase_is_in_text_inside_a_raises_block",
        "test_phrase_in_text_and_a_length_check_in_one_assert",
    ],
)
def test_a_presence_check_beside_a_behavior_helper_is_a_behavior_test(test_name):
    assert fixture_shapes(PROSE_NEAR_MISS_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_yaml_safe_load_field_is_present",
        "test_json_load_key_is_present",
        "test_yaml_safe_load_all_document_is_present",
    ],
)
def test_a_presence_check_on_parsed_data_is_a_behavior_test(test_name):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_phrase_is_in_text_read_through_a_wrapped_path_name",
        "test_phrase_is_in_text_read_through_a_joined_path_name",
    ],
)
def test_a_name_bound_to_a_markdown_path_counts_anywhere_in_the_path_expression(
    test_name,
):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "prose-pin"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_every_line_assert_is_a_presence_check",
        "test_unpacked_body_contains_phrase",
        "test_starred_unpacking_binds_every_name",
    ],
)
def test_loop_variables_and_unpacked_names_of_markdown_text_are_markdown_text(
    test_name,
):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "prose-pin"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_linter_result_has_no_error_phrase",
        "test_validator_result_has_no_error_phrase",
    ],
)
def test_a_presence_check_on_a_validator_result_is_a_behavior_test(test_name):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_stripped_lowercased_text_contains_phrase",
        "test_replaced_and_trimmed_text_contains_phrase",
        "test_joined_lines_contain_phrase",
        "test_partitioned_text_contains_phrase",
    ],
)
def test_a_presence_check_on_text_through_str_methods_is_a_prose_pin(test_name):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "prose-pin"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_slicing_helper_result_contains_phrase",
        "test_no_arg_helper_that_reads_markdown_contains_phrase",
    ],
)
def test_a_presence_check_on_the_result_of_a_text_transform_helper_is_a_prose_pin(
    test_name,
):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "prose-pin"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_collapsed_whitespace_text_contains_phrase",
        "test_compiled_pattern_sub_result_contains_phrase",
        "test_match_group_helper_result_contains_phrase",
        "test_findall_result_contains_phrase",
        "test_finditer_match_group_contains_phrase",
        "test_joined_text_list_helper_contains_phrase",
        "test_module_constant_from_a_transform_call_contains_phrase",
        "test_module_constant_from_a_loader_call_contains_phrase",
    ],
)
def test_a_presence_check_on_regex_derived_or_joined_text_is_a_prose_pin(test_name):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "prose-pin"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_list_of_offending_lines_has_no_error_phrase",
        "test_joined_list_of_built_messages_has_no_error_phrase",
        "test_module_constant_from_a_linter_call_has_no_error_phrase",
    ],
)
def test_a_presence_check_on_a_list_or_constant_that_is_not_text_is_a_behavior_test(
    test_name,
):
    assert fixture_shapes(TAINT_FIXTURE)[test_name] == "behavior"


LIST_JOIN_MODULE = """
def body(text):
    out = []
    for line in text.splitlines():
        out.append(line)
    return "\\n".join(out)
"""

TEST_USING_LIST_JOIN = """
from pathlib import Path

SECTION = body(Path("docs/guide.md").read_text(encoding="utf-8"))


def test_phrase_is_in_constant_section():
    assert "phrase" in SECTION
"""


def test_list_join_transform_defined_in_conftest_reaches_a_module_constant(tmp_path):
    write_tests(tmp_path, "conftest.py", LIST_JOIN_MODULE)
    write_tests(tmp_path, "test_guide.py", TEST_USING_LIST_JOIN)
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_constant_section": "prose-pin"
    }


def test_a_helper_that_returns_a_linter_result_is_not_a_text_transform():
    name = "test_helper_that_returns_a_linter_result_has_no_error_phrase"
    assert fixture_shapes(TAINT_FIXTURE)[name] == "behavior"


READ_GUIDE = 'Path("docs/guide.md").read_text(encoding="utf-8")'


def module_source(*lines: str) -> str:
    return "\n".join(lines) + "\n"


REBINDING_SOURCES = {
    "a_lint_result_rebinding_the_text_name": (
        module_source(
            "from pathlib import Path",
            "",
            "",
            "def test_x():",
            f"    text = {READ_GUIDE}",
            "    text = lint(text)",
            '    assert "bad" not in text',
        ),
        "behavior",
    ),
    "a_helper_that_reassigns_its_parameter_to_a_lint_result": (
        module_source(
            "from pathlib import Path",
            "",
            "",
            "def _checked(text):",
            "    text = lint(text)",
            "    return text",
            "",
            "",
            "def test_x():",
            f'    assert "bad" not in _checked({READ_GUIDE})',
        ),
        "behavior",
    ),
    "a_parameter_shadowing_a_module_text_constant": (
        module_source(
            "from pathlib import Path",
            "",
            f"GUIDE = {READ_GUIDE}",
            "",
            "",
            "def test_x(GUIDE):",
            '    assert "bad" not in GUIDE',
        ),
        "behavior",
    ),
    "a_non_text_local_shadowing_a_module_text_constant": (
        module_source(
            "from pathlib import Path",
            "",
            f"GUIDE = {READ_GUIDE}",
            "",
            "",
            "def test_x():",
            "    GUIDE = build()",
            '    assert "bad" not in GUIDE',
        ),
        "behavior",
    ),
    "a_parameter_reassigned_to_text": (
        module_source(
            "from pathlib import Path",
            "",
            "",
            "def test_x(guide):",
            f"    guide = {READ_GUIDE}",
            '    assert "bad" not in guide',
        ),
        "behavior",
    ),
    "a_chain_of_text_preserving_rebindings": (
        module_source(
            "from pathlib import Path",
            "",
            "",
            "def test_x():",
            f"    text = {READ_GUIDE}",
            "    text = text.strip()",
            '    assert "phrase" in text',
        ),
        "prose-pin",
    ),
}


@pytest.mark.parametrize(
    ("source", "expected"),
    REBINDING_SOURCES.values(),
    ids=REBINDING_SOURCES.keys(),
)
def test_a_name_is_markdown_text_only_when_every_binding_in_its_scope_is_text(
    tmp_path, source, expected
):
    write_tests(tmp_path, "test_guide.py", source)
    assert shapes_by_name("--dir", str(tmp_path)) == {"test_x": expected}


CHECK_MODULE = """
def check(text):
    return text[1:]
"""

ATTRIBUTE_CALL_SOURCES = {
    "a_bare_call_to_the_helper": ("check(text)", "prose-pin"),
    "a_method_of_an_unrelated_object_with_the_helper_name": (
        "linter.check(text)",
        "behavior",
    ),
}


@pytest.mark.parametrize(
    ("call", "expected"),
    ATTRIBUTE_CALL_SOURCES.values(),
    ids=ATTRIBUTE_CALL_SOURCES.keys(),
)
def test_a_transform_call_matches_a_bare_name_not_a_method_of_another_object(
    tmp_path, call, expected
):
    write_tests(tmp_path, "conftest.py", CHECK_MODULE)
    write_tests(
        tmp_path,
        "test_guide.py",
        module_source(
            "from pathlib import Path",
            "",
            "",
            "def test_x():",
            f"    text = {READ_GUIDE}",
            f'    assert "bad" not in {call}',
        ),
    )
    assert shapes_by_name("--dir", str(tmp_path)) == {"test_x": expected}


@pytest.mark.parametrize(
    "import_line",
    ["import guide_helpers", "from pkg import guide_helpers"],
)
def test_a_call_through_an_imported_helper_module_matches_its_loaders_and_transforms(
    tmp_path, import_line
):
    write_tests(tmp_path, "guide_helpers.py", LOADER_MODULE + TRANSFORM_MODULE)
    write_tests(
        tmp_path,
        "test_guide.py",
        module_source(
            import_line,
            "",
            "",
            "def test_loader():",
            '    assert "p" in guide_helpers.load_guide()',
            "",
            "",
            "def test_transform():",
            "    text = guide_helpers.load_guide()",
            '    assert "p" in guide_helpers.section(text)',
        ),
    )
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_loader": "prose-pin",
        "test_transform": "prose-pin",
    }


@pytest.mark.parametrize(
    "test_name",
    [
        "test_match_over_text_that_was_rebound_has_no_error_phrase",
        "test_module_list_rebound_to_a_lint_result_has_no_error_phrase",
        "test_module_list_shadowed_by_a_parameter_has_no_error_phrase",
        "test_local_empty_list_shadowing_the_module_list_contains_phrase",
        "test_module_path_rebound_to_a_build_result_has_no_error_phrase",
        "test_module_path_shadowed_by_a_parameter_has_no_error_phrase",
        "test_module_pattern_shadowed_by_a_parameter_has_no_error_phrase",
    ],
)
def test_a_match_list_path_or_pattern_name_is_derived_only_when_every_binding_is(
    test_name,
):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_walrus_rebinding_to_a_lint_result_has_no_error_phrase",
        "test_with_target_rebinding_the_text_name_has_no_error_phrase",
        "test_except_target_rebinding_the_text_name_has_no_error_phrase",
    ],
)
def test_a_walrus_with_or_except_target_is_a_binding_of_the_text_name(test_name):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_aliased_list_that_gets_a_built_item_has_no_error_phrase",
        "test_list_passed_to_a_call_has_no_error_phrase",
        "test_list_appended_to_from_a_nested_function_has_no_error_phrase",
    ],
)
def test_a_list_that_escapes_is_not_text(test_name):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_markdown_written_under_tmp_path_and_read_back",
        "test_markdown_read_inline_from_under_tmp_path",
        "test_markdown_written_under_a_tmp_path_factory_directory",
        "test_markdown_read_through_a_path_constructor_of_another_fixture",
        "test_markdown_read_under_a_subdirectory_alias_of_tmp_path",
    ],
)
def test_markdown_rooted_at_a_fixture_parameter_is_not_committed_markdown(test_name):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_search_method_of_a_checker_object_on_text_is_present",
        "test_match_method_of_a_checker_object_on_text_with_a_keyword_is_present",
    ],
)
def test_a_search_method_of_a_non_regex_object_is_not_a_presence_check(test_name):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "behavior"


@pytest.mark.parametrize(
    "test_name",
    [
        "test_module_list_joined_contains_phrase",
        "test_module_path_read_contains_phrase",
        "test_list_of_lines_joined_contains_phrase",
        "test_committed_markdown_read_beside_an_unrelated_fixture_contains_phrase",
        "test_committed_markdown_path_with_a_fixture_in_the_middle_contains_phrase",
        "test_committed_markdown_read_under_an_alias_also_bound_to_a_committed_path_contains_phrase",
        "test_regex_search_of_text_is_present",
        "test_regex_search_with_keyword_arguments_is_present",
        "test_compiled_pattern_search_of_text_is_present",
    ],
)
def test_the_precise_forms_beside_the_rejected_ones_stay_prose_pins(test_name):
    assert fixture_shapes(SCOPE_FIXTURE)[test_name] == "prose-pin"


def test_copying_a_scope_copies_every_field_into_a_new_set():
    fields = dataclasses.fields(audit.Scope)
    scope = audit.Scope(**{f.name: {f.name} for f in fields})
    copied = scope.copy()
    assert [
        (
            getattr(copied, f.name) == {f.name},
            getattr(copied, f.name) is not getattr(scope, f.name),
        )
        for f in fields
    ] == [(True, True)] * len(fields)


HELPER_WITH_ASSERTS = """
from pathlib import Path


def assert_fact(text, phrase):
    assert phrase in text


def assert_valid(value):
    assert validate(value)


def assert_guide_has(phrase):
    assert phrase in load_guide()


def load_guide():
    return Path("docs/guide.md").read_text(encoding="utf-8")
"""

ASSERT_HELPER_TESTS = module_source(
    "from unittest import mock",
    "",
    "",
    "def test_fact_checked_on_loaded_markdown():",
    f"    text = {READ_GUIDE}",
    '    assert_fact(text, "phrase")',
    "",
    "",
    "def test_fact_checked_on_a_built_value():",
    '    assert_fact(build(), "phrase")',
    "",
    "",
    "def test_validity_checked_on_loaded_markdown():",
    f"    text = {READ_GUIDE}",
    "    assert_valid(text)",
    "",
    "",
    "def test_fact_and_a_raises_block():",
    f"    text = {READ_GUIDE}",
    "    with pytest.raises(ValueError):",
    '        assert_fact(text, "phrase")',
    "",
    "",
    "def test_mock_assert_beside_a_presence_check():",
    f"    text = {READ_GUIDE}",
    "    callback = mock.Mock()",
    "    callback.assert_called_once()",
    '    assert "phrase" in text',
)

ASSERT_HELPER_SHAPES = {
    "test_fact_checked_on_loaded_markdown": "prose-pin",
    "test_fact_checked_on_a_built_value": "behavior",
    "test_validity_checked_on_loaded_markdown": "behavior",
    "test_fact_and_a_raises_block": "behavior",
    "test_mock_assert_beside_a_presence_check": "behavior",
}


@pytest.mark.parametrize(
    ("helper_name", "import_line"),
    [
        ("conftest.py", ""),
        ("guide_helpers.py", "from guide_helpers import assert_fact, assert_valid\n"),
    ],
)
def test_an_assert_helper_that_only_checks_presence_on_its_parameters_is_a_prose_check(
    tmp_path, helper_name, import_line
):
    write_tests(tmp_path, helper_name, HELPER_WITH_ASSERTS)
    write_tests(
        tmp_path,
        "test_guide.py",
        import_line
        + "from pathlib import Path\nimport pytest\n\n\n"
        + ASSERT_HELPER_TESTS,
    )
    assert shapes_by_name("--dir", str(tmp_path)) == ASSERT_HELPER_SHAPES


def test_an_assert_helper_defined_in_the_test_module_itself_stays_a_behavior_helper(
    tmp_path,
):
    write_tests(
        tmp_path,
        "test_guide.py",
        "from pathlib import Path\n\n\n"
        "def assert_fact(text, phrase):\n"
        "    assert phrase in text\n\n\n"
        "def test_fact_checked_on_loaded_markdown():\n"
        f"    text = {READ_GUIDE}\n"
        '    assert_fact(text, "phrase")\n',
    )
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_fact_checked_on_loaded_markdown": "behavior"
    }


def test_rows_are_relative_to_the_repo_root_the_caller_passes(tmp_path):
    source = "def test_x():\n    assert 1\n"
    path = tmp_path / "test_x.py"
    rows = audit.classify_source(path, source, tmp_path) + audit.audit_source(
        path, source, tmp_path, audit.BASE_REF
    )
    assert [row.path for row in rows] == ["test_x.py", "test_x.py"]


TRANSFORM_MODULE = """
def section(text):
    return text[1:]
"""

TEST_USING_TRANSFORM = """
from pathlib import Path


def test_phrase_is_in_section():
    text = Path("docs/guide.md").read_text(encoding="utf-8")
    assert "phrase" in section(text)
"""


def test_text_transform_defined_in_conftest_is_recognised(tmp_path):
    write_tests(tmp_path, "conftest.py", TRANSFORM_MODULE)
    write_tests(tmp_path, "test_guide.py", TEST_USING_TRANSFORM)
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_section": "prose-pin"
    }


def test_test_methods_of_a_test_class_and_async_tests_are_audited_other_classes_are_not():
    assert fixture_shapes(DISCOVERY_FIXTURE) == {
        "test_method_phrase_is_in_text": "prose-pin",
        "test_async_phrase_is_in_text": "prose-pin",
    }


LOADER_MODULE = """
from pathlib import Path


def load_guide():
    return Path("docs/guide.md").read_text(encoding="utf-8")
"""

TEST_USING_LOADER = """
def test_phrase_is_in_guide():
    assert "phrase" in load_guide()
"""


@pytest.mark.parametrize(
    ("helper_name", "import_line"),
    [
        ("conftest.py", ""),
        ("guide_helpers.py", "from guide_helpers import load_guide\n"),
    ],
)
def test_loader_defined_in_conftest_or_sibling_helpers_is_recognised(
    tmp_path, helper_name, import_line
):
    write_tests(tmp_path, helper_name, LOADER_MODULE)
    write_tests(tmp_path, "test_guide.py", import_line + TEST_USING_LOADER)
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_guide": "prose-pin"
    }


@pytest.mark.parametrize("module", audit.SEEDED_HELPER_MODULES)
def test_every_seeded_helper_module_resolves_to_its_own_file_in_the_repo(module):
    path = audit.seeded_module_path(module, REPO_ROOT)
    assert path.is_file(), module


def test_seeded_skill_doc_helper_loader_is_recognised(tmp_path):
    write_tests(
        tmp_path,
        "test_arch.py",
        "import skill_doc_helpers\n\n\n"
        "def test_phrase_is_in_full_text():\n"
        "    assert 'phrase' in skill_doc_helpers.cd_test_architecture_full_text()\n",
    )
    assert shapes_by_name("--dir", str(tmp_path)) == {
        "test_phrase_is_in_full_text": "prose-pin"
    }


# --- discovery ----------------------------------------------------------------


def test_fixture_directories_are_not_audited_when_walking_a_parent(tmp_path):
    for fixtures_dir in ("fixtures/a", "fixtures/b", "fixtures/c"):
        write_tests(
            tmp_path / fixtures_dir, "test_x.py", "def test_x():\n    assert 1\n"
        )
    write_tests(tmp_path, "test_real.py", "def test_real():\n    assert 1\n")
    assert list(shapes_by_name("--dir", str(tmp_path))) == ["test_real"]


def test_a_file_named_with_a_test_suffix_is_audited_and_a_plain_module_is_not(
    tmp_path,
):
    source = "def test_it():\n    assert 1 == 1\n"
    write_tests(tmp_path, "guide_test.py", source)
    write_tests(tmp_path, "helper.py", source.replace("test_it", "test_ignored"))
    assert shapes_by_name("--dir", str(tmp_path)) == {"test_it": "behavior"}


BROKEN_SOURCE = "def test_never_closes(:\n    assert 1\n"


@pytest.mark.parametrize(
    "extra_args", [(), ("--count",)], ids=["json-output", "count-output"]
)
def test_a_syntax_error_exits_2_names_the_file_and_prints_nothing_on_stdout(
    tmp_path, extra_args
):
    # Written at run time: a committed broken file fails the repo's ruff hook.
    broken = write_tests(tmp_path, "sample_broken.py", BROKEN_SOURCE)
    result = run_audit("--glob", str(broken), *extra_args)
    assert (result.returncode, "sample_broken.py" in result.stderr, result.stdout) == (
        2,
        True,
        "",
    )


@pytest.mark.parametrize(
    ("test_name", "expected_shape"),
    [
        ("test_function_is_callable", "trivial-assert"),
        ("test_value_is_not_none", "trivial-assert"),
        ("test_value_is_instance_of_one_of_two_types", "trivial-assert"),
        ("test_every_assert_is_trivial", "trivial-assert"),
        ("test_instance_check_then_equality", "behavior"),
        ("test_callable_inside_a_raises_block", "behavior"),
        ("test_not_none_with_a_mock_assert_call", "behavior"),
        ("test_not_none_with_an_assert_helper_call", "behavior"),
        ("test_without_any_assert", "behavior"),
        ("test_value_is_none", "behavior"),
        ("test_callable_with_two_arguments", "behavior"),
        ("test_function_is_not_callable", "behavior"),
        ("test_assert_only_inside_a_nested_def", "behavior"),
    ],
)
def test_assert_shape_decides_trivial_assert_or_behavior(test_name, expected_shape):
    assert fixture_shapes(TRIVIAL_FIXTURE)[test_name] == expected_shape


def test_a_report_row_has_exactly_the_documented_keys():
    row = fixture_rows(NEAR_MISS_FIXTURE)[0]
    assert sorted(row) == sorted(
        ["path", "name", "line", "class", "repeated_name", "marked", "marker_error"]
    )


# --- repeated names -----------------------------------------------------------


def test_prose_pin_repeated_in_three_modules_is_listed_once_per_module_and_flagged():
    rows = [t for t in fixture_rows(REPEATED_GLOB) if t["name"] == REPEATED_NAME]
    assert [(t["class"], t["repeated_name"]) for t in rows] == [("prose-pin", True)] * 3


def test_name_in_exactly_two_modules_is_not_repeated():
    two_module_name = "test_name_that_repeats_in_only_two_modules"
    rows = fixture_rows(REPEATED_GLOB)
    assert [t["repeated_name"] for t in rows if t["name"] == two_module_name] == [
        False,
        False,
    ]


def test_prose_pin_outranks_trivial_assert_when_both_match():
    assert fixture_shapes(REPEATED_GLOB)["test_phrase_search_is_not_none"] == (
        "prose-pin"
    )


def test_repeated_names_lists_names_defined_in_three_or_more_modules(tmp_path):
    rows = []
    for module, source in {
        "a": "def test_everywhere():\n    assert 1\n\n\ndef test_in_two():\n    assert 1\n",
        "b": "def test_everywhere():\n    assert 1\n\n\ndef test_in_two():\n    assert 1\n",
        "c": "def test_everywhere():\n    assert 1\n",
    }.items():
        path = write_tests(tmp_path, f"test_{module}.py", source)
        rows += audit.classify_source(path, source, REPO_ROOT)
    assert audit.repeated_names(rows) == {"test_everywhere"}


# --- the allowlist ------------------------------------------------------------


def write_allowlist(tmp_path, entries) -> str:
    path = tmp_path / "allowlist.json"
    path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
    return str(path)


def test_allowlisted_repeated_name_stays_flagged_as_repeated(tmp_path):
    allowlist = write_allowlist(
        tmp_path, [{"name": REPEATED_NAME, "reason": "one pin per rep module"}]
    )
    rows = audited_tests("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    assert [t["repeated_name"] for t in rows if t["name"] == REPEATED_NAME] == [
        True
    ] * 3


GLOB_ENTRY = {"name": "test_phrase_*", "reason": "all of them"}
NO_REASON_ENTRY = {"name": REPEATED_NAME, "reason": ""}
STALE_ENTRY = {"name": "test_matches_nothing", "reason": "left over"}
GLOB_REJECTION = "glob pattern"
NO_REASON_REJECTION = "empty reason"
STALE_REJECTION = "matches no repeated name"


@pytest.fixture
def default_scope(tmp_path, monkeypatch):
    """The default scope swapped for three modules that each define REPEATED_NAME."""
    scope = tmp_path / "default_scope"
    for module in "abc":
        write_tests(
            scope / module, "test_m.py", f"def {REPEATED_NAME}():\n    assert 1 == 1\n"
        )
    # double-waiver: B3 — the real default scope is the ten-directory repo walk
    monkeypatch.setattr(audit, "default_dirs", lambda: [str(scope)])
    return scope


def full_scope_errors(allowlist: str) -> str:
    with pytest.raises(audit.AuditError) as raised:
        audit.run(["--allowlist", allowlist])
    return "\n".join(raised.value.args)


def test_neither_dir_nor_glob_audits_the_default_directories(default_scope):
    assert audit_run("--count") == "3\n"


@pytest.mark.parametrize(
    ("entry", "rejection"),
    [(GLOB_ENTRY, GLOB_REJECTION), (NO_REASON_ENTRY, NO_REASON_REJECTION)],
    ids=["glob-entry", "empty-reason-entry"],
)
def test_a_glob_or_empty_reason_entry_exits_2_names_the_entry_and_the_reason(
    tmp_path, entry, rejection
):
    allowlist = write_allowlist(tmp_path, [entry])
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    assert (
        result.returncode,
        entry["name"] in result.stderr,
        rejection in result.stderr,
        result.stdout,
    ) == (2, True, True, "")


def test_a_stale_entry_exits_2_on_a_full_scope_run(tmp_path, default_scope):
    message = full_scope_errors(write_allowlist(tmp_path, [STALE_ENTRY]))
    assert (STALE_ENTRY["name"] in message, STALE_REJECTION in message) == (True, True)


def test_every_bad_entry_is_named_in_one_full_scope_run(tmp_path, default_scope):
    entries = [GLOB_ENTRY, NO_REASON_ENTRY, STALE_ENTRY]
    message = full_scope_errors(write_allowlist(tmp_path, entries))
    named = [e["name"] for e in entries if e["name"] in message]
    assert named == [e["name"] for e in entries]


def test_a_valid_entry_for_a_repeated_name_passes_a_full_scope_run(
    tmp_path, default_scope
):
    allowlist = write_allowlist(
        tmp_path, [{"name": REPEATED_NAME, "reason": "one per module"}]
    )
    assert audit.run(["--allowlist", allowlist, "--count"]) == "3\n"


def test_a_glob_run_is_a_subset_and_ignores_a_stale_entry(tmp_path):
    allowlist = write_allowlist(tmp_path, [STALE_ENTRY])
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", allowlist)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize(
    ("entry", "rejection"),
    [(GLOB_ENTRY, GLOB_REJECTION), (NO_REASON_ENTRY, NO_REASON_REJECTION)],
    ids=["glob-entry", "empty-reason-entry"],
)
def test_a_glob_or_empty_reason_entry_is_rejected_on_a_dir_subset_run(
    tmp_path, entry, rejection
):
    subset = tmp_path / "subset"
    write_tests(subset, "test_one.py", "def test_one():\n    assert 1 == 1\n")
    allowlist = write_allowlist(tmp_path, [entry])
    result = run_audit("--dir", str(subset), "--allowlist", allowlist)
    assert (result.returncode, entry["name"] in result.stderr) == (2, True)
    assert rejection in result.stderr


def test_a_subset_run_ignores_an_entry_for_a_name_repeated_outside_it(tmp_path):
    for module in ("a", "b", "c"):
        write_tests(
            tmp_path / "outside" / module,
            "test_dup.py",
            "def test_dup():\n    assert 1 == 1\n",
        )
    subset = tmp_path / "subset"
    write_tests(subset, "test_one.py", "def test_one():\n    assert 1 == 1\n")
    allowlist = write_allowlist(
        tmp_path, [{"name": "test_dup", "reason": "per module"}]
    )
    result = run_audit("--dir", str(subset), "--allowlist", allowlist)
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize(
    "contents",
    [
        pytest.param("not json", id="not-json"),
        pytest.param('{"entries": "x"}', id="entries-not-a-list"),
        pytest.param("[]", id="top-level-list"),
        pytest.param('{"entries": [{"name": "t"}]}', id="entry-without-reason"),
    ],
)
def test_a_malformed_allowlist_exits_2_and_names_the_file(tmp_path, contents):
    allowlist = tmp_path / "allowlist.json"
    allowlist.write_text(contents, encoding="utf-8")
    result = run_audit("--glob", REPEATED_GLOB, "--allowlist", str(allowlist))
    assert (result.returncode, "allowlist.json" in result.stderr) == (2, True)


def test_a_missing_allowlist_exits_2_and_names_the_file(tmp_path):
    result = run_audit(
        "--glob", REPEATED_GLOB, "--allowlist", str(tmp_path / "absent.json")
    )
    assert (result.returncode, "absent.json" in result.stderr) == (2, True)


def test_the_shipped_allowlist_holds_only_exact_names_with_a_reason():
    entries = audit.load_allowlist(audit.DEFAULT_ALLOWLIST)
    assert audit.allowlist_errors(entries, set(), False) == []


# --- contract-pin markers -----------------------------------------------------


def marker_rows(rows) -> dict[str, tuple[bool, str | None]]:
    return {t["name"]: (t["marked"], t["marker_error"]) for t in rows}


@pytest.mark.parametrize(
    ("test_name", "marked"),
    [
        ("test_marker_above_the_def", True),
        ("test_marker_above_the_decorator", True),
        ("test_marker_with_no_category", False),
        ("test_marker_with_an_unknown_category", False),
        ("test_marker_with_an_empty_detail", False),
        ("test_marker_separated_from_the_def_by_a_blank_line", False),
        ("test_no_marker", False),
    ],
)
def test_contract_pin_marker_marks_only_a_valid_category_with_detail_above_the_def(
    test_name, marked
):
    rows = marker_rows(fixture_rows(MARKED_FIXTURE))
    assert rows[test_name][0] is marked


@pytest.mark.parametrize(
    ("test_name", "error_fragment"),
    [
        ("test_marker_with_no_category", "category"),
        ("test_marker_with_an_unknown_category", "important"),
        ("test_marker_with_an_empty_detail", "detail"),
    ],
)
def test_a_rejected_marker_names_the_reason_in_marker_error(test_name, error_fragment):
    rows = marker_rows(fixture_rows(MARKED_FIXTURE))
    assert error_fragment in rows[test_name][1]


@pytest.mark.parametrize("category", sorted(audit.STRUCTURAL_CATEGORIES))
def test_every_structural_category_with_a_detail_is_a_valid_marker(category):
    payload = f"{category}: some detail"
    assert audit.marker_error(payload, REPO_ROOT, audit.BASE_REF) is None


def test_a_valid_marker_or_no_marker_leaves_marker_error_empty():
    rows = marker_rows(fixture_rows(MARKED_FIXTURE))
    assert [rows[n][1] for n in ("test_marker_above_the_def", "test_no_marker")] == [
        None,
        None,
    ]


def test_a_marker_on_line_one_marks_a_def_on_line_two():
    source = "# contract-pin: path: hooks/py.sh\ndef test_pin():\n    assert 1\n"
    (row,) = audit.audit_source(
        Path("test_line_one.py"), source, REPO_ROOT, audit.BASE_REF
    )
    assert (row.marked, row.marker_error) == (True, None)


def test_a_def_on_line_one_has_no_marker_above_it():
    (row,) = audit.audit_source(
        Path("test_line_one.py"),
        "def test_pin():\n    assert 1\n",
        REPO_ROOT,
        audit.BASE_REF,
    )
    assert (row.marked, row.marker_error) == (False, None)


def test_classifying_a_source_does_not_check_fix_markers_against_git():
    source = "# contract-pin: fix:abc1234\ndef test_pin():\n    assert 1\n"
    (row,) = audit.classify_source(Path("test_classify_only.py"), source, REPO_ROOT)
    # audit_source would report "fix commit abc1234 not found" for this marker.
    assert (row.shape, row.marked, row.marker_error) == ("behavior", False, None)


MARKED_TEST_TEMPLATE = """from pathlib import Path


# contract-pin: fix:{sha}
def test_guard_is_in_skill_text():
    text = Path("SKILL.md").read_text(encoding="utf-8")
    assert "guard" in text
"""


@pytest.fixture
def no_inherited_git_env(monkeypatch):
    """Hooks export GIT_DIR and friends; in-process audit calls would inherit them."""
    for key in set(os.environ) - set(clean_env()):
        monkeypatch.delenv(key)


def commit(repo, subject: str) -> str:
    git(repo, "commit", "--allow-empty", "-m", subject)
    return git(repo, "rev-parse", "HEAD")


def make_repo(tmp_path):
    return init_repo(tmp_path / "repo")


@pytest.fixture
def fix_repo(tmp_path, monkeypatch, no_inherited_git_env):
    """A temp repo standing in for REPO_ROOT, where fix shas are checked."""
    repo = make_repo(tmp_path)
    monkeypatch.setattr(audit, "REPO_ROOT", repo)
    return repo


def audit_marked_test(tmp_path, sha: str) -> dict:
    """Audit a marked test file that lives outside any git repo."""
    test_file = write_tests(
        tmp_path / "suite",
        "test_marked_by_sha.py",
        MARKED_TEST_TEMPLATE.format(sha=sha),
    )
    (row,) = json.loads(audit_run("--glob", str(test_file)))["tests"]
    return row


@pytest.mark.parametrize(
    ("subject", "marked"),
    [
        ("fix: guard branch", True),
        ("fix(ship)!: guard", True),
        ("feat: add guard", False),
    ],
)
def test_fix_marker_is_valid_only_for_a_fix_subject_on_origin_main(
    tmp_path, fix_repo, subject, marked
):
    commit(fix_repo, "chore: base")
    sha = commit(fix_repo, subject)
    tip = commit(fix_repo, "chore: later work")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", tip)
    assert audit_marked_test(tmp_path, sha)["marked"] is marked


def test_fix_marker_for_a_commit_that_does_not_exist_is_unmarked_and_names_the_sha(
    tmp_path, fix_repo
):
    tip = commit(fix_repo, "chore: base")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", tip)
    row = audit_marked_test(tmp_path, "0123456789abcdef")
    assert (row["marked"], "0123456789abcdef" in row["marker_error"]) == (False, True)


def test_fix_marker_for_a_commit_only_on_a_side_branch_is_unmarked_and_names_the_sha(
    tmp_path, fix_repo
):
    base = commit(fix_repo, "chore: base")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", base)
    git(fix_repo, "checkout", "-q", "-b", "side")
    sha = commit(fix_repo, "fix: only on the side branch")
    row = audit_marked_test(tmp_path, sha)
    assert (row["marked"], sha in row["marker_error"]) == (False, True)


def test_a_fix_commit_off_origin_main_names_origin_main_not_its_resolved_sha(
    tmp_path, fix_repo
):
    base = commit(fix_repo, "chore: base")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", base)
    git(fix_repo, "checkout", "-q", "-b", "side")
    sha = commit(fix_repo, "fix: only on the side branch")
    error = audit_marked_test(tmp_path, sha)["marker_error"]
    assert ("origin/main" in error, base in error) == (True, False)


@pytest.mark.parametrize(
    "sha", ["--output=x", "abc123", "ABCDEF1"], ids=["option-like", "short", "upper"]
)
def test_fix_marker_with_a_malformed_sha_is_unmarked_and_names_the_sha(
    tmp_path, no_inherited_git_env, sha
):
    row = audit_marked_test(tmp_path, sha)
    assert (
        row["marked"],
        sha in row["marker_error"],
        "hex" in row["marker_error"],
    ) == (
        False,
        True,
        True,
    )


def test_fix_marker_without_an_origin_main_ref_is_unmarked_and_names_the_sha(
    tmp_path, fix_repo
):
    sha = commit(fix_repo, "fix: guard branch")
    row = audit_marked_test(tmp_path, sha)
    assert (row["marked"], sha in row["marker_error"]) == (False, True)


def test_a_git_timeout_is_reported_apart_from_a_missing_commit(
    tmp_path, fix_repo, monkeypatch
):
    sha = commit(fix_repo, "fix: guard branch")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", sha)
    monkeypatch.setattr(audit, "GIT_TIMEOUT_SECONDS", 0)
    error = audit_marked_test(tmp_path, sha)["marker_error"]
    assert ("timed out" in error, "not found" in error) == (True, False)


GIT_SHIM = """#!{python}
import os
import sys

with open({log!r}, "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
os.execv({git!r}, [{git!r}, *sys.argv[1:]])
"""


@pytest.fixture
def git_calls(tmp_path, monkeypatch) -> Path:
    """A `git` ahead on PATH that logs each call's arguments, then runs real git."""
    log = tmp_path / "git-calls.log"
    log.touch()
    shim_dir = tmp_path / "git-shim"
    shim_dir.mkdir()
    shim = shim_dir / "git"
    real_git = shutil.which("git")
    shim.write_text(
        GIT_SHIM.format(python=sys.executable, log=str(log), git=real_git),
        encoding="utf-8",
    )
    shim.chmod(0o755)
    # double-waiver: B1 — a logging wrapper at the git subprocess boundary, delegating to real git
    monkeypatch.setenv("PATH", f"{shim_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def test_one_sha_cited_by_two_tests_is_checked_against_git_once(
    tmp_path, fix_repo, git_calls
):
    sha = commit(fix_repo, "fix: guard branch")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", sha)
    marked = MARKED_TEST_TEMPLATE.format(sha=sha)
    second = marked.split("\n\n\n", 1)[1].replace("test_guard", "test_other_guard")
    write_tests(tmp_path / "suite", "test_twice.py", marked + "\n\n" + second)
    rows = json.loads(audit_run("--dir", str(tmp_path / "suite")))["tests"]
    subject_lookups = [
        line for line in git_calls.read_text().splitlines() if line.startswith("show ")
    ]
    assert ([row["marked"] for row in rows], len(subject_lookups)) == ([True, True], 1)


def test_resolve_base_ref_returns_the_commit_origin_main_points_at(fix_repo):
    tip = commit(fix_repo, "chore: base")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", tip)
    assert audit.resolve_base_ref(fix_repo) == tip


def test_resolve_base_ref_without_origin_main_raises_an_audit_error_naming_it(
    fix_repo,
):
    commit(fix_repo, "chore: base")
    with pytest.raises(audit.AuditError, match="origin/main"):
        audit.resolve_base_ref(fix_repo)


def test_one_run_resolves_origin_main_once_and_checks_every_marker_against_that_commit(
    tmp_path, fix_repo, git_calls
):
    first = commit(fix_repo, "fix: first guard")
    second = commit(fix_repo, "fix: second guard")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", second)
    marked = MARKED_TEST_TEMPLATE.format(sha=first)
    other = MARKED_TEST_TEMPLATE.format(sha=second).split("\n\n\n", 1)[1]
    other = other.replace("test_guard", "test_other_guard")
    write_tests(tmp_path / "suite", "test_two.py", marked + "\n\n" + other)
    audit_run("--dir", str(tmp_path / "suite"))
    calls = git_calls.read_text().splitlines()
    resolutions = [c for c in calls if "origin/main^{commit}" in c]
    compared_against = {c.split()[-1] for c in calls if c.startswith("merge-base")}
    assert (len(resolutions), compared_against) == (1, {second})


def test_a_timed_out_marker_check_is_remembered_for_the_rest_of_the_run(
    fix_repo, monkeypatch
):
    sha = commit(fix_repo, "fix: guard branch")
    git(fix_repo, "update-ref", "refs/remotes/origin/main", sha)
    with monkeypatch.context() as patched:
        patched.setattr(audit, "GIT_TIMEOUT_SECONDS", 0)
        timed_out = audit.fix_commit_error(sha, fix_repo, audit.BASE_REF)
    again = audit.fix_commit_error(sha, fix_repo, audit.BASE_REF)
    assert ("timed out" in timed_out, again) == (True, timed_out)


# --- CLI contract -------------------------------------------------------------

CI_LOCAL = REPO_ROOT / "scripts" / "ci-local.sh"
IGNORE_PREFIX = "--ignore="


def ci_local_pytest_targets() -> list[str]:
    """The directories and `--ignore=` flags ci-local.sh's `_pytest_targets`
    expands to, unsharded. Runs the real definitions in bash."""
    text = CI_LOCAL.read_text(encoding="utf-8")
    defs = text[text.index("PYTEST_DIRS=(") : text.index("# Why the impact selection")]
    # Unset: a CI shard job exports CI_LOCAL_SHARD, which would shard the list.
    script = (
        "unset CI_LOCAL_SHARD\n"
        + defs
        + '\n_pytest_targets; printf "%s\\n" "${PYTEST_TARGETS[@]}"\n'
    )
    result = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True, check=True
    )
    return result.stdout.split()


def ci_local_directories() -> list[str]:
    return [t for t in ci_local_pytest_targets() if not t.startswith(IGNORE_PREFIX)]


def ci_local_ignores() -> list[str]:
    return [
        t.removeprefix(IGNORE_PREFIX)
        for t in ci_local_pytest_targets()
        if t.startswith(IGNORE_PREFIX)
    ]


def test_unknown_class_exits_2_and_names_the_class_with_nothing_on_stdout():
    result = run_audit(
        "--glob", NEAR_MISS_FIXTURE, "--class", "no-such-class", "--count"
    )
    assert (result.returncode, "no-such-class" in result.stderr, result.stdout) == (
        2,
        True,
        "",
    )


def test_missing_dir_exits_2_and_names_the_dir_with_nothing_on_stdout(tmp_path):
    missing = tmp_path / "no_such_dir"
    result = run_audit("--dir", str(missing), "--count")
    assert (result.returncode, "no_such_dir" in result.stderr, result.stdout) == (
        2,
        True,
        "",
    )


def test_class_filter_keeps_only_tests_of_that_class():
    assert shapes_by_name("--glob", NEAR_MISS_FIXTURE, "--class", "behavior") == {
        "test_parsed_frontmatter_name_equals_plan": "behavior"
    }


def test_count_respects_the_class_filter():
    result = run_audit("--glob", NEAR_MISS_FIXTURE, "--class", "prose-pin", "--count")
    assert result.stdout == "1\n"


def test_unmarked_keeps_only_tests_without_a_valid_marker():
    every_row = marker_rows(fixture_rows(MARKED_FIXTURE))
    unmarked_rows = marker_rows(audited_tests("--glob", MARKED_FIXTURE, "--unmarked"))
    assert sorted(unmarked_rows) == sorted(
        name for name, (marked, _) in every_row.items() if not marked
    )


def test_the_default_scope_is_the_directories_ci_local_runs_pytest_over():
    defaults = [Path(d).relative_to(REPO_ROOT).as_posix() for d in audit.default_dirs()]
    assert defaults == ci_local_directories()


def test_the_ignored_files_are_the_ones_ci_local_ignores():
    assert list(audit.DEFAULT_IGNORES) == ci_local_ignores()


def test_directories_in_a_different_order_with_trailing_slashes_give_identical_output(
    tmp_path,
):
    for name in ("alpha", "beta"):
        write_tests(
            tmp_path / name,
            f"test_{name}.py",
            f"def test_{name}():\n    assert 1 == 1\n",
        )
    first = run_audit("--dir", str(tmp_path / "alpha"), "--dir", str(tmp_path / "beta"))
    second = run_audit(
        "--dir", f"{tmp_path / 'beta'}/", "--dir", f"{tmp_path / 'alpha'}/"
    )
    assert (first.returncode, first.stdout) == (0, second.stdout)


def table_cells(*args: str) -> list[list[str]]:
    result = run_audit("--format", "text", *args)
    assert result.returncode == 0, result.stderr
    return [line.split() for line in result.stdout.splitlines()]


def test_text_format_prints_a_per_file_table_of_class_counts_and_unmarked():
    path = "tests/scripts/fixtures/test_audit/sample_near_miss.py"
    assert table_cells("--glob", NEAR_MISS_FIXTURE) == [
        ["path", "prose-pin", "trivial-assert", "behavior", "unmarked"],
        [path, "1", "0", "1", "2"],
    ]


def test_text_format_lists_files_in_path_order():
    rows = table_cells("--glob", REPEATED_GLOB)[1:]
    assert [row[0] for row in rows] == [
        f"tests/scripts/fixtures/test_audit/rep_{letter}/sample_rep.py"
        for letter in "abc"
    ]


def test_text_format_counts_only_the_tests_that_pass_the_filter():
    (_, row) = table_cells("--glob", NEAR_MISS_FIXTURE, "--class", "prose-pin")
    assert row[1:] == ["1", "0", "0", "1"]


def test_count_wins_over_the_text_format():
    result = run_audit("--glob", NEAR_MISS_FIXTURE, "--format", "text", "--count")
    assert result.stdout == "2\n"


# --- --deleted-since ----------------------------------------------------------

SUITE_AT_BASE = {
    "test_a.py": "def test_kept():\n    assert 1\n\n\ndef test_removed():\n    assert 1\n",
    # Non-ASCII source: the blobs of a ref are read as bytes, sized in bytes.
    "test_a_unicode.py": 'def test_unicode_kept():\n    """héllo – wörld ✓"""\n    assert 1\n',
    "test_b.py": "def test_in_a_deleted_file():\n    assert 1\n",
    "fixtures/test_c.py": "def test_in_fixtures():\n    assert 1\n",
    "helper.py": "def test_not_in_a_test_file():\n    assert 1\n",
}


def write_suite(suite, files: dict[str, str]) -> None:
    for relative, source in files.items():
        write_tests(suite / Path(relative).parent, Path(relative).name, source)


def commit_all(repo, subject: str) -> str:
    git(repo, "add", "-A")
    return commit(repo, subject)


@pytest.fixture
def repo_with_deleted_tests(tmp_path, no_inherited_git_env):
    """A suite under repo/suite; the second commit drops two tests and adds one."""
    repo = make_repo(tmp_path)
    suite = repo / "suite"
    write_suite(suite, SUITE_AT_BASE)
    base = commit_all(repo, "chore: base suite")
    (suite / "test_b.py").unlink()
    write_suite(
        suite,
        {
            "test_a.py": "def test_kept():\n    assert 1\n\n\ndef test_added():\n    assert 1\n"
        },
    )
    commit_all(repo, "refactor: prune tests")
    return suite, base


def deleted_rows(suite, base, *extra: str) -> list[dict]:
    result = run_audit("--dir", str(suite), "--deleted-since", base, *extra)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["deleted"]


def test_deleted_since_lists_tests_present_at_the_ref_and_absent_now(
    repo_with_deleted_tests,
):
    suite, base = repo_with_deleted_tests
    resolved = suite.resolve()
    assert deleted_rows(suite, base) == [
        {"path": (resolved / "test_a.py").as_posix(), "name": "test_removed"},
        {
            "path": (resolved / "test_b.py").as_posix(),
            "name": "test_in_a_deleted_file",
        },
    ]


def test_deleted_tests_are_relative_to_the_repo_root_the_caller_passes(
    repo_with_deleted_tests,
):
    suite, base = repo_with_deleted_tests
    deleted = audit.deleted_tests(
        audit.read_reference(base, [str(suite)]), [], suite.parent.resolve()
    )
    assert {d.path for d in deleted} == {
        "suite/test_a.py",
        "suite/test_a_unicode.py",
        "suite/test_b.py",
    }


def test_deleting_a_method_beside_a_same_named_method_of_another_class_is_reported(
    tmp_path, no_inherited_git_env
):
    repo = make_repo(tmp_path)
    suite = repo / "suite"
    both = (
        "class TestA:\n    def test_x(self):\n        assert 1\n\n\n"
        "class TestB:\n    def test_x(self):\n        assert 1\n"
    )
    write_suite(suite, {"test_a.py": both})
    base = commit_all(repo, "chore: base suite")
    write_suite(
        suite,
        {"test_a.py": "class TestB:\n    def test_x(self):\n        assert 1\n"},
    )
    commit_all(repo, "refactor: drop one method")
    assert deleted_rows(suite, base) == [
        {"path": (suite.resolve() / "test_a.py").as_posix(), "name": "TestA.test_x"}
    ]


def test_deleted_since_in_text_format_prints_one_path_and_name_per_line(
    repo_with_deleted_tests,
):
    suite, base = repo_with_deleted_tests
    result = run_audit("--dir", str(suite), "--deleted-since", base, "--format", "text")
    resolved = suite.resolve()
    assert result.stdout.splitlines() == [
        f"{(resolved / 'test_a.py').as_posix()}::test_removed",
        f"{(resolved / 'test_b.py').as_posix()}::test_in_a_deleted_file",
    ]


def test_deleted_since_with_count_prints_the_number_of_deleted_tests(
    repo_with_deleted_tests,
):
    suite, base = repo_with_deleted_tests
    result = run_audit("--dir", str(suite), "--deleted-since", base, "--count")
    assert result.stdout == "2\n"


@pytest.mark.parametrize("ref", ["no-such-ref", "--output=x"])
def test_deleted_since_with_an_invalid_ref_exits_2_and_names_the_ref(
    repo_with_deleted_tests, ref
):
    suite, _ = repo_with_deleted_tests
    result = run_audit("--dir", str(suite), f"--deleted-since={ref}")
    assert (result.returncode, ref in result.stderr, result.stdout) == (2, True, "")


def test_deleted_since_with_only_a_glob_exits_2_and_asks_for_a_dir():
    result = run_audit("--glob", NEAR_MISS_FIXTURE, "--deleted-since", "HEAD")
    assert (result.returncode, "--deleted-since needs --dir" in result.stderr) == (
        2,
        True,
    )
    assert result.stdout == ""


# --- --measure ----------------------------------------------------------------

REPORT_HEADING = "Test-shape baseline"
REPORT_COUNT = 100
REPORT_TIMES = [10, 12, 11]
REPORT_CHURN = 4


@pytest.fixture
def report_lines() -> list[str]:
    return audit.format_measurement_report(
        REPORT_HEADING, REPORT_COUNT, REPORT_TIMES, REPORT_CHURN
    ).splitlines()


def test_measurement_report_shows_the_heading_first(report_lines):
    assert report_lines[0] == f"## {REPORT_HEADING}"


def test_measurement_report_shows_the_collected_test_count(report_lines):
    assert f"- Tests collected: {REPORT_COUNT}" in report_lines


def test_measurement_report_shows_the_median_of_the_timed_runs(report_lines):
    assert "- Median wall time over 3 runs: 11 s (runs: 10, 12, 11 s)" in report_lines


def test_measurement_report_shows_the_churn_count(report_lines):
    assert f"- Prose-pin churn (last 90 days): {REPORT_CHURN}" in report_lines


def test_measurement_report_rounds_float_timings_to_one_decimal_place():
    report = audit.format_measurement_report(
        REPORT_HEADING, REPORT_COUNT, [10.04, 12.26, 11.54], REPORT_CHURN
    ).splitlines()
    assert "- Median wall time over 3 runs: 11.5 s (runs: 10, 12.3, 11.5 s)" in report


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("tests/a.py::t\n\n12345 tests collected in 2.31s\n", 12345),
        ("tests/a.py::t\n\n1 test collected in 0.01s\n", 1),
    ],
)
def test_collected_count_is_read_from_the_pytest_summary_line(output, expected):
    assert audit.parse_collected_count(output) == expected


def test_collected_count_without_a_summary_line_is_an_error():
    with pytest.raises(audit.AuditError):
        audit.parse_collected_count("no summary here\n")


def log_entry(sha: str, *files: str) -> str:
    return f"\0{sha}\n\n" + "".join(f"{name}\n" for name in files)


PROSE_FILES = {"tests/repo/test_x.py"}
CHURN_DIRS = ["tests/repo", "tests/docs"]
MEASURED_CHURN_LOG = (
    log_entry("a1", "tests/repo/test_x.py")
    + log_entry("b2", "tests/repo/test_x.py", "README.md")
    + log_entry("c3", "README.md")
)
MEASURED_RUN_SECONDS = [10, 12, 11]


def clock_ticking(durations):
    """A perf_counter whose successive start/stop pairs span `durations`."""
    ticks = iter(tick for duration in durations for tick in (0, duration))
    return lambda: next(ticks)


BASE_SHA = "a" * 40


@pytest.fixture
def measure_inputs(monkeypatch):
    """--measure with its git reads, pytest runs, and clock doubled.

    Returns what the doubles saw: `pytest_calls` as (args, targets) per run, and
    `refs_seen` as the ref each git read was given.
    """
    seen = SimpleNamespace(pytest_calls=[], refs_seen=[])

    def prose_pin_files(ref, dirs, repo_root):
        seen.refs_seen.append(ref)
        return PROSE_FILES

    def churn_log_of_pins(repo_root, base_ref):
        seen.refs_seen.append(base_ref)
        return MEASURED_CHURN_LOG

    def run_pytest_collecting_five(pytest_args, pytest_targets, repo_root):
        seen.pytest_calls.append((tuple(pytest_args), tuple(pytest_targets)))
        return "5 tests collected in 0.1s\n"

    # double-waiver: B2 — origin/main resolves only in a checkout that has the remote ref
    monkeypatch.setattr(audit, "resolve_base_ref", lambda repo_root: BASE_SHA)
    # double-waiver: B2 — the prose-pin files at origin/main depend on the checkout's remote refs
    monkeypatch.setattr(audit, "prose_pin_files_at_ref", prose_pin_files)
    # double-waiver: B2 — the origin/main git log depends on the checkout's remote refs
    monkeypatch.setattr(audit, "churn_log", churn_log_of_pins)
    # double-waiver: B2 — wall-clock timing is ambient state
    monkeypatch.setattr(
        audit, "time", SimpleNamespace(perf_counter=clock_ticking(MEASURED_RUN_SECONDS))
    )
    # double-waiver: B3 — pytest over the ten directories, four times, takes minutes
    monkeypatch.setattr(audit, "run_pytest", run_pytest_collecting_five)
    return seen


def test_measure_ignores_the_filter_flags_and_runs_the_suite_ci_local_runs(
    measure_inputs,
):
    report = audit.run(
        ["--measure", REPORT_HEADING, "--dir", "/no/such/dir", "--glob", "nothing*"]
    )
    assert (
        report.splitlines()[0],
        "- Tests collected: 5" in report.splitlines(),
        {targets for _, targets in measure_inputs.pytest_calls},
    ) == (f"## {REPORT_HEADING}", True, {tuple(ci_local_pytest_targets())})


def test_measure_runs_pytest_once_to_collect_and_three_times_to_time(measure_inputs):
    audit.run(["--measure", REPORT_HEADING])
    collecting = ["--collect-only" in args for args, _ in measure_inputs.pytest_calls]
    assert collecting == [True, False, False, False]


def test_measure_reads_every_ref_as_the_one_commit_it_resolved(measure_inputs):
    audit.run(["--measure", REPORT_HEADING])
    assert measure_inputs.refs_seen == [BASE_SHA, BASE_SHA]


def test_measure_leaves_the_files_ci_local_ignores_out_of_the_prose_pin_churn(
    measure_inputs, monkeypatch
):
    ignored = audit.DEFAULT_IGNORES[0]
    # double-waiver: B2 — the prose-pin files at origin/main depend on the checkout's remote refs
    monkeypatch.setattr(
        audit,
        "prose_pin_files_at_ref",
        lambda ref, dirs, repo_root: {*PROSE_FILES, ignored},
    )
    # double-waiver: B2 — the origin/main git log depends on the checkout's remote refs
    monkeypatch.setattr(
        audit,
        "churn_log",
        lambda repo_root, base_ref: MEASURED_CHURN_LOG + log_entry("d4", ignored),
    )
    report = audit.run(["--measure", REPORT_HEADING])
    assert "- Prose-pin churn (last 90 days): 2" in report.splitlines()


def test_measure_reports_the_churn_of_the_prose_pin_files(measure_inputs):
    report = audit.run(["--measure", REPORT_HEADING])
    assert "- Prose-pin churn (last 90 days): 2" in report.splitlines()


def test_measure_reports_the_median_and_each_timed_run(measure_inputs):
    report = audit.run(["--measure", REPORT_HEADING])
    assert (
        "- Median wall time over 3 runs: 11 s (runs: 10, 12, 11 s)"
        in report.splitlines()
    )


def test_measure_uses_the_given_repo_root_for_churn_pytest_and_target_paths(
    measure_inputs, monkeypatch, tmp_path
):
    root = (tmp_path / "other-repo").resolve()
    (root / "suite").mkdir(parents=True)
    roots_seen = []

    def churn_log_recording(repo_root, base_ref):
        roots_seen.append(repo_root)
        return MEASURED_CHURN_LOG

    def run_pytest_recording(pytest_args, pytest_targets, repo_root):
        roots_seen.append(repo_root)
        measure_inputs.pytest_calls.append((tuple(pytest_args), tuple(pytest_targets)))
        return "5 tests collected in 0.1s\n"

    # double-waiver: B2 — the git log of origin/main depends on the checkout's remote refs
    monkeypatch.setattr(audit, "churn_log", churn_log_recording)
    # double-waiver: B3 — pytest over a suite, four times, takes minutes
    monkeypatch.setattr(audit, "run_pytest", run_pytest_recording)
    audit.measure(REPORT_HEADING, [str(root / "suite")], root)
    assert (set(roots_seen), measure_inputs.pytest_calls[-1][1][0]) == ({root}, "suite")


def test_measure_exits_2_when_pytest_fails(measure_inputs, monkeypatch, capsys):
    def run_pytest_failing(pytest_args, pytest_targets, repo_root):
        raise audit.AuditError("pytest exited 1")

    # double-waiver: B3 — a real failing pytest run over the ten directories takes minutes
    monkeypatch.setattr(audit, "run_pytest", run_pytest_failing)
    code = audit.main(["--measure", REPORT_HEADING])
    captured = capsys.readouterr()
    assert (code, captured.out, "pytest exited 1" in captured.err) == (2, "", True)


def test_churn_counts_commits_that_touch_a_prose_pin_file():
    log = log_entry("a1", "tests/repo/test_x.py") + log_entry("b2", "README.md")
    assert audit.count_churn(log, PROSE_FILES, CHURN_DIRS) == 1


def test_churn_skips_a_commit_that_also_touches_python_outside_the_test_directories():
    log = log_entry("a1", "tests/repo/test_x.py", "scripts/tool.py")
    assert audit.count_churn(log, PROSE_FILES, CHURN_DIRS) == 0


def test_churn_keeps_a_commit_that_touches_only_python_inside_the_test_directories():
    log = log_entry("a1", "tests/repo/test_x.py", "tests/docs/helper.py")
    assert audit.count_churn(log, PROSE_FILES, CHURN_DIRS) == 1


def test_churn_keeps_a_commit_that_touches_non_python_files_outside_the_test_directories():
    log = log_entry("a1", "tests/repo/test_x.py", "README.md")
    assert audit.count_churn(log, PROSE_FILES, CHURN_DIRS) == 1


def test_churn_of_an_empty_log_is_zero():
    assert audit.count_churn("", PROSE_FILES, CHURN_DIRS) == 0


PROSE_PIN_SOURCE = """from pathlib import Path


def test_phrase_is_in_skill_text():
    text = Path("SKILL.md").read_text(encoding="utf-8")
    assert "phrase" in text
"""
BEHAVIOR_SOURCE = "def test_sum():\n    assert 1 + 1 == 2\n"


@pytest.fixture
def repo_at_origin_main(tmp_path, monkeypatch, no_inherited_git_env):
    """A temp repo standing in for REPO_ROOT; `commit_files` advances origin/main."""
    repo = make_repo(tmp_path).resolve()
    monkeypatch.setattr(audit, "REPO_ROOT", repo)

    def commit_files(subject: str, files: dict[str, str]) -> None:
        write_suite(repo, files)
        git(repo, "add", "-A")
        tip = commit(repo, subject)
        git(repo, "update-ref", "refs/remotes/origin/main", tip)

    return repo, commit_files


def test_churn_log_and_count_churn_count_prose_pin_commits_in_a_real_history(
    repo_at_origin_main,
):
    repo, commit_files = repo_at_origin_main
    commit_files("test: add pin", {"tests/repo/test_x.py": PROSE_PIN_SOURCE})
    commit_files("docs: unrelated", {"README.md": "readme\n"})
    commit_files(
        "feat: tool and pin edit",
        {"tests/repo/test_x.py": PROSE_PIN_SOURCE + "\n", "scripts/tool.py": "x = 1\n"},
    )
    log = audit.churn_log(repo, audit.BASE_REF)
    assert audit.count_churn(log, PROSE_FILES, CHURN_DIRS) == 1


def test_prose_pin_files_at_ref_lists_only_files_holding_a_prose_pin(
    repo_at_origin_main,
):
    repo, commit_files = repo_at_origin_main
    commit_files(
        "test: add suite",
        {"suite/test_pin.py": PROSE_PIN_SOURCE, "suite/test_sum.py": BEHAVIOR_SOURCE},
    )
    pins = audit.prose_pin_files_at_ref(audit.BASE_REF, [str(repo / "suite")], repo)
    assert pins == {"suite/test_pin.py"}


def test_run_pytest_exits_nonzero_as_an_audit_error(tmp_path):
    failing = write_tests(
        tmp_path / "failing", "test_fails.py", "def test_fails():\n    assert False\n"
    )
    with pytest.raises(audit.AuditError) as raised:
        audit.run_pytest(["-q"], [str(failing.parent)], tmp_path)
    assert "exited 1" in raised.value.args[0]


POSIX_ONLY = pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX")
CHILD_SLEEPS_SCRIPT = """
import subprocess
import sys
import time

child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
with open({pid_file!r}, "w", encoding="utf-8") as pid_file:
    pid_file.write(str(child.pid))
time.sleep(60)
"""
CHILD_EXIT_WAIT_SECONDS = 10
RUN_COMMAND_TIMEOUT_SECONDS = 3


def process_is_gone(pid: int) -> bool:
    deadline = time.monotonic() + CHILD_EXIT_WAIT_SECONDS
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


@POSIX_ONLY
def test_a_command_that_times_out_is_killed_together_with_its_children(tmp_path):
    pid_file = tmp_path / "child.pid"
    script = CHILD_SLEEPS_SCRIPT.format(pid_file=str(pid_file))
    with pytest.raises(audit.CommandError, match="timed out"):
        audit.run_command(
            [sys.executable, "-c", script], tmp_path, RUN_COMMAND_TIMEOUT_SECONDS
        )
    assert process_is_gone(int(pid_file.read_text(encoding="utf-8")))


def wait_for_file(path: Path) -> None:
    deadline = time.monotonic() + CHILD_EXIT_WAIT_SECONDS
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.05)


@POSIX_ONLY
def test_an_interrupted_command_is_killed_together_with_its_children_and_the_interrupt_propagates(
    tmp_path, monkeypatch
):
    pid_file = tmp_path / "child.pid"
    real_communicate = subprocess.Popen.communicate
    interrupts = []

    def interrupt_once(self, *args, **kwargs):
        if interrupts:
            return real_communicate(self, *args, **kwargs)
        interrupts.append(self)
        wait_for_file(pid_file)
        raise KeyboardInterrupt

    monkeypatch.setattr(subprocess.Popen, "communicate", interrupt_once)
    script = CHILD_SLEEPS_SCRIPT.format(pid_file=str(pid_file))
    with pytest.raises(KeyboardInterrupt):
        audit.run_command(
            [sys.executable, "-c", script], tmp_path, RUN_COMMAND_TIMEOUT_SECONDS
        )
    assert process_is_gone(int(pid_file.read_text(encoding="utf-8")))


@POSIX_ONLY
def test_killing_a_finished_command_whose_group_is_empty_is_not_an_error():
    """macOS raises PermissionError from killpg when only the unreaped leader is left."""
    process = subprocess.Popen(
        [sys.executable, "-c", "pass"], stdout=subprocess.PIPE, start_new_session=True
    )
    process.stdout.read()  # EOF: the command has exited, and is not yet reaped
    try:
        audit.kill_process_tree(process)
    finally:
        process.stdout.close()
        process.wait(timeout=RUN_COMMAND_TIMEOUT_SECONDS)


@pytest.fixture
def repo_without_origin_main(fix_repo):
    commit(fix_repo, "chore: base")
    return fix_repo


@pytest.mark.parametrize(
    "read_git",
    [
        lambda repo: audit.churn_log(repo, audit.BASE_REF),
        lambda repo: audit.prose_pin_files_at_ref(audit.BASE_REF, [str(repo)], repo),
        lambda repo: audit.read_reference(audit.BASE_REF, [str(repo)]),
    ],
    ids=["churn_log", "prose_pin_files_at_ref", "read_reference"],
)
def test_a_git_read_of_a_ref_the_repo_lacks_raises_an_audit_error_naming_the_ref(
    repo_without_origin_main, read_git
):
    with pytest.raises(audit.AuditError, match="origin/main"):
        read_git(repo_without_origin_main)


@pytest.mark.parametrize(
    "output",
    [
        b"not a header\n",
        b"abc blob\n",
        b"abc tree 3\nxyz\n",
        b"abc blob 3",
        b"abc blob three\nxyz\n",
    ],
)
def test_a_batch_output_with_a_bad_header_is_an_audit_error(output):
    with pytest.raises(audit.AuditError, match="unexpected git cat-file output"):
        audit.parse_batch_output(output)


@pytest.mark.parametrize(
    "argv",
    [
        ["--measure", REPORT_HEADING],
        ["--dir", "{suite}", "--deleted-since", "origin/main"],
    ],
    ids=["measure", "deleted-since"],
)
def test_a_repo_without_origin_main_exits_2_with_nothing_on_stdout(
    repo_without_origin_main, capsys, argv
):
    suite = repo_without_origin_main / "suite"
    suite.mkdir()
    code = audit.main([a.format(suite=suite) for a in argv])
    captured = capsys.readouterr()
    assert (code, captured.out, "origin/main" in captured.err) == (2, "", True)


# --- reading the reference commit ----------------------------------------------


def test_renames_since_lists_only_the_renames_inside_the_audited_dirs(fix_repo):
    suite = fix_repo / "suite"
    source = "def test_a():\n    assert 1\n"
    write_tests(suite, "test_a.py", source)
    write_tests(fix_repo / "docs", "a.md", "text\n")
    base = commit_all(fix_repo, "chore: base")
    git(fix_repo, "mv", "suite/test_a.py", "suite/test_b.py")
    git(fix_repo, "mv", "docs/a.md", "docs/b.md")
    renamed = audit.renames_since(base, [str(suite)], fix_repo.resolve())
    assert renamed == {
        (fix_repo / "suite" / "test_b.py").resolve(): (
            fix_repo / "suite" / "test_a.py"
        ).resolve()
    }


def test_the_test_file_listing_runs_under_the_bulk_git_timeout(fix_repo, monkeypatch):
    suite = fix_repo / "suite"
    write_tests(suite, "test_a.py", "def test_a():\n    assert 1\n")
    commit_all(fix_repo, "chore: base")
    timeouts = {}
    real_run_git = audit.run_git

    def recording_run_git(cwd, args, timeout=None):
        timeouts[args[0]] = timeout
        return real_run_git(cwd, args, timeout)

    monkeypatch.setattr(audit, "run_git", recording_run_git)
    audit.list_test_blobs("HEAD", [str(suite)], fix_repo.resolve())
    assert timeouts["ls-tree"] == audit.GIT_BULK_TIMEOUT_SECONDS
