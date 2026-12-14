"""The shared site kernel: the types and helpers every family builds targets from."""

from __future__ import annotations

import ast
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.mutations_code import (
    _site_table,
    _targets,
    reactivity,
    setup_family,
    surface,
)
from eval_fixture_gen_lib.mutations_code._site_table import TableSite, parse_table
from eval_fixture_gen_lib.mutations_code._targets import Defect, site_targets

MOVED_TYPES = {"Defect": _targets, "TableSite": _site_table, "SeedSpec": _site_table}
MUTATIONS_DIR = Path(surface.__file__).parent


@pytest.mark.parametrize("name", sorted(MOVED_TYPES))
def test_a_shared_site_type_is_defined_in_the_kernel_not_in_surface(name):
    home = MOVED_TYPES[name]

    assert getattr(home, name).__module__ == home.__name__


def _moved_types_taken_from_surface(source: str) -> list[str]:
    """Moved types a module pulls from `surface`: by name, or as `surface.<Type>`."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("surface"):
            found += [alias.name for alias in node.names if alias.name in MOVED_TYPES]
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "surface"
            and node.attr in MOVED_TYPES
        ):
            found.append(node.attr)
    return found


def test_no_module_takes_a_moved_type_from_surface():
    importers = {
        path.name: found
        for path in MUTATIONS_DIR.glob("*.py")
        if (found := _moved_types_taken_from_surface(path.read_text(encoding="utf-8")))
    }

    assert importers == {}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("from .surface import Defect, parse_surface_sites\n", ["Defect"]),
        (
            "from eval_fixture_gen_lib.mutations_code.surface import TableSite\n",
            ["TableSite"],
        ),
        ("from . import surface\nx = surface.SeedSpec\n", ["SeedSpec"]),
        ("from .surface import parse_surface_sites\n", []),
    ],
)
def test_the_surface_import_scan_finds_each_way_to_take_a_moved_type(source, expected):
    assert _moved_types_taken_from_surface(source) == expected


# --- site_targets: one rule for turning sites into planted-edit targets ---

DEFECT = Defect(
    "kern-test", "lens", "a planted defect", "alpha|beta", ("error",), "Detect"
)
TEXT_FIELDS = ("message",)
PY_TEXT = "first = 1\nsecond = 2\nvalue = 3\n"


def build(entries, **kwargs):
    kwargs.setdefault("text_fields", TEXT_FIELDS)
    return site_targets(DEFECT, entries, **kwargs)


def test_a_site_whose_old_text_occurs_once_is_open_on_its_own_line():
    (target,) = build([("mod.py", PY_TEXT, TableSite("value = 3", "value = 4"))])

    assert target.blocked is None
    assert target.finding_id.endswith("line-3")
    assert [edit.new for edit in target.edits] == ["value = 4"]


def test_a_site_whose_old_text_is_absent_is_blocked_with_no_edit():
    (target,) = build([("mod.py", PY_TEXT, TableSite("missing = 9", "missing = 8"))])

    assert "0 occurrences" in target.blocked
    assert target.edits == ()


def test_a_site_whose_old_text_occurs_twice_is_blocked_and_the_reason_states_the_count():
    text = "x = 1\nx = 1\n"

    (target,) = build([("mod.py", text, TableSite("x = 1", "x = 2"))])

    assert "2 occurrences" in target.blocked


def test_a_sites_own_block_wins_over_the_occurrence_count():
    text = "x = 1\nx = 1\n"
    site = TableSite("x = 1", "x = 2", blocked="the site's own reason")

    (target,) = build([("mod.py", text, site)])

    assert target.blocked == "the site's own reason"


def test_two_sites_on_one_line_get_distinct_finding_ids():
    text = "value = 3\n"
    sites = [TableSite("value = 3", "value = 4"), TableSite("value = 3", "value = 5")]

    first, second = build([("mod.py", text, site) for site in sites])

    assert first.finding_id != second.finding_id


def test_the_names_hook_result_reaches_each_target_and_receives_the_site_context():
    seen = []

    def names(path, text, site, line):
        seen.append((path, text, site, line))
        return ("probe",)

    site = TableSite("value = 3", "value = 4")
    (target,) = build([("mod.py", PY_TEXT, site)], names=names)

    assert target.near.names == ("probe",)
    assert seen == [("mod.py", PY_TEXT, site, 3)]


def test_the_places_hook_result_reaches_each_target():
    site = TableSite("value = 3", "value = 4")

    (target,) = build([("mod.py", PY_TEXT, site)], places=lambda s: (("loc", 1),))

    assert target.near.places == (("loc", 1),)


def test_the_text_fields_argument_reaches_each_target():
    (target,) = build(
        [("mod.py", PY_TEXT, TableSite("value = 3", "value = 4"))],
        text_fields=("a", "b"),
    )

    assert target.match["textFields"] == ["a", "b"]


def test_the_line_hook_replaces_the_default_line_rule():
    site = TableSite("value = 3", "value = 4")

    (target,) = build([("mod.py", PY_TEXT, site)], line_of=lambda text, s: 9)

    assert target.finding_id.endswith("line-9")


def test_the_hazard_check_applies_only_to_python_files_and_only_when_asked():
    text = "def f():\n    return 1\n"
    site = TableSite("return 1", "return (")

    py_on, js_on = (
        build([(path, text, site)], hazard=True)[0] for path in ("mod.py", "mod.js")
    )
    (py_off,) = build([("mod.py", text, site)])

    assert py_on.blocked
    assert js_on.blocked is None
    assert py_off.blocked is None


# --- one parser for every site table, and a collected error that names each bad row ---

SURFACE_TABLE = "## lv-demo mod.py README.md\n@ doc-x old => new\n"


def _bad_rows(error: pytest.ExceptionInfo) -> list[str]:
    return str(error.value).splitlines()[1:]


@pytest.mark.parametrize(
    ("parse", "family", "site"),
    [
        (surface.parse_surface_sites, "surface", "@ doc-x old => new"),
        (reactivity.parse_reactivity_sites, "reactivity", "@ react-x old ==> new"),
        (setup_family.parse_setup_sites, "setup_family", "@ setup-x CLAUDE.md"),
    ],
    ids=["surface", "reactivity", "setup"],
)
def test_a_site_before_any_seed_line_is_an_error_naming_family_row_and_text(
    parse, family, site
):
    with pytest.raises(ValueError) as error:
        parse(f"\n\n{site}\n## lv-demo mod.py\n")

    message = str(error.value)
    assert message.startswith(f"{family} site table")
    assert _bad_rows(error) == [
        f"  row 1: a site comes before any `##` seed line: {site!r}"
    ]


@pytest.mark.parametrize(
    ("parse", "family", "table"),
    [
        (
            surface.parse_surface_sites,
            "surface",
            "## lv-demo mod.py\n@ doc-x a => b\nnope\n",
        ),
        (
            reactivity.parse_reactivity_sites,
            "reactivity",
            "## lv-demo Seed.tsx\n@ react-x a ==> b\nnope\n",
        ),
        (
            setup_family.parse_setup_sites,
            "setup_family",
            "## lv-s\n@ setup-x a.md\n- one\nnope\n",
        ),
    ],
    ids=["surface", "reactivity", "setup"],
)
def test_an_unreadable_line_is_an_error_naming_family_row_and_text(
    parse, family, table
):
    row = len(table.splitlines())

    with pytest.raises(ValueError) as error:
        parse(table)

    assert str(error.value).startswith(f"{family} site table")
    assert _bad_rows(error) == [f"  row {row}: unreadable site-table line: 'nope'"]


def test_a_setup_site_header_without_a_path_is_an_error_naming_row_and_text():
    with pytest.raises(ValueError) as error:
        setup_family.parse_setup_sites("## lv-s\n@ setup-x\n- one\n")

    assert str(error.value).startswith("setup_family site table")
    assert _bad_rows(error) == [
        "  row 2: an `@` line holds a kind and a path: '@ setup-x'"
    ]


def test_every_problem_is_reported_in_one_error():
    table = "@ doc-x a => b\n## lv-demo mod.py\n@ doc-y a => b\nnope\n"

    with pytest.raises(ValueError) as error:
        surface.parse_surface_sites(table)

    assert [row.split(": ")[0] for row in _bad_rows(error)] == ["  row 1", "  row 4"]


def test_an_unreadable_seed_line_does_not_turn_its_sites_into_more_errors():
    with pytest.raises(ValueError) as error:
        reactivity.parse_reactivity_sites("## lv-demo\n@ react-x a ==> b\n- more\n")

    assert _bad_rows(error) == [
        "  row 1: a `##` line holds a stem and code file: '## lv-demo'"
    ]


def test_a_table_names_the_family_that_asked_for_the_parse():
    with pytest.raises(ValueError, match=r"^a11y_family site table"):
        surface.parse_surface_sites("nope\n", "a11y_family")


@pytest.mark.parametrize(
    ("arrow", "with_readme", "table"),
    [
        (" => ", True, "## lv-demo mod.py README.md\n@ doc-x gone =>\n"),
        (" ==> ", False, "## lv-demo mod.py\n@ doc-x gone ==>\n"),
    ],
    ids=["surface-arrow", "reactivity-arrow"],
)
def test_a_trailing_arrow_with_nothing_after_it_deletes_the_text(
    arrow, with_readme, table
):
    (spec,) = parse_table(table, arrow=arrow, with_readme=with_readme, family="t")

    assert spec.sites["doc-x"] == [TableSite("gone", "")]


def test_a_bare_block_line_with_no_site_above_it_is_unreadable_not_a_crash():
    with pytest.raises(ValueError) as error:
        surface.parse_surface_sites("## lv-demo mod.py\n-\n")

    assert _bad_rows(error) == ["  row 2: unreadable site-table line: '-'"]


def test_only_a_table_with_a_readme_column_takes_a_third_field_on_its_seed_line():
    (with_readme,) = surface.parse_surface_sites("## lv-demo mod.py README.md\n")
    with pytest.raises(ValueError) as error:
        reactivity.parse_reactivity_sites("## lv-demo Seed.tsx README.md\n")

    assert with_readme.readme == "README.md"
    assert _bad_rows(error) == [
        "  row 1: a `##` line holds a stem and code file: '## lv-demo Seed.tsx README.md'"
    ]


@pytest.mark.parametrize(
    ("table", "row", "text"),
    [
        ("## lv-demo mod.py\n@ rename\n", 2, "@ rename"),
        ("## lv-demo mod.py\n@ rename scope old\n", 2, "@ rename scope old"),
        (
            "## lv-demo mod.py\n@ rename scope old new extra\n",
            2,
            "@ rename scope old new extra",
        ),
    ],
    ids=["bare", "two-words", "four-words"],
)
def test_a_rename_row_without_exactly_scope_old_and_new_is_an_error_naming_the_row(
    table, row, text
):
    with pytest.raises(ValueError) as error:
        surface.parse_surface_sites(table)

    assert str(error.value).startswith("surface site table")
    assert _bad_rows(error) == [
        f"  row {row}: a `rename` row holds a scope, an old name and a new name: {text!r}"
    ]


@pytest.mark.parametrize(
    ("table", "kind"),
    [
        ("## lv-demo mod.py\n@ rename f a b\n@ rename f c d\n", "rename"),
        ("## lv-demo mod.py\n@ reword a => b\n@ reword c => d\n", "reword"),
    ],
    ids=["rename", "reword"],
)
def test_a_second_rename_or_reword_row_for_one_seed_is_an_error_naming_the_row(
    table, kind
):
    second = table.splitlines()[2]

    with pytest.raises(ValueError) as error:
        surface.parse_surface_sites(table)

    assert _bad_rows(error) == [f"  row 3: a seed takes one `{kind}` row: {second!r}"]


def test_a_second_rename_row_is_fine_under_another_seed():
    table = "## a mod.py\n@ rename f a b\n## b mod.py\n@ rename f c d\n"

    specs = surface.parse_surface_sites(table)

    assert [spec.rename for spec in specs] == [("f", "a", "b"), ("f", "c", "d")]


@pytest.mark.parametrize(
    ("parse", "family", "table"),
    [
        (
            surface.parse_surface_sites,
            "surface",
            "## lv-demo mod.py\n@ doc-x old -> new\n",
        ),
        (
            reactivity.parse_reactivity_sites,
            "reactivity",
            "## lv-demo Seed.tsx\n@ react-x old => new\n",
        ),
    ],
    ids=["surface", "reactivity"],
)
def test_a_one_line_site_with_text_but_no_arrow_is_an_error_naming_the_row(
    parse, family, table
):
    row = table.splitlines()[1]

    with pytest.raises(ValueError) as error:
        parse(table)

    assert str(error.value).startswith(f"{family} site table")
    assert len(_bad_rows(error)) == 1
    assert _bad_rows(error)[0].startswith("  row 2: a one-line site holds old text")
    assert _bad_rows(error)[0].endswith(f": {row!r}")


def test_a_site_with_no_inline_text_or_with_lines_opens_a_block():
    table = "## lv-demo mod.py\n@ doc-x\n- a\n+ b\n@ doc-y [lines]\n- c\n"

    (spec,) = surface.parse_surface_sites(table)

    assert spec.sites["doc-x"] == [TableSite("a", "b")]
    assert spec.sites["doc-y"] == [TableSite("c\n", "")]


def _calls_in_function(module, name: str) -> set[str]:
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    (function,) = (
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    return {
        node.func.id
        for node in ast.walk(function)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }


@pytest.mark.parametrize(
    ("module", "name"),
    [(surface, "parse_surface_sites"), (reactivity, "parse_reactivity_sites")],
)
def test_the_surface_and_reactivity_parsers_are_configured_calls_of_parse_table(
    module, name
):
    assert _calls_in_function(module, name) == {"parse_table"}


def _functions_named(source: str, name: str) -> list[str]:
    return [
        node.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]


def test_no_module_defines_a_function_named_parse_sites():
    defining = [
        path.stem
        for path in MUTATIONS_DIR.glob("*.py")
        if _functions_named(path.read_text(encoding="utf-8"), "parse_sites")
    ]

    assert defining == []


def test_the_parse_sites_scan_finds_a_nested_function_by_name():
    source = "def helper():\n    def parse_sites(table):\n        pass\n"

    assert _functions_named(source, "parse_sites") == ["parse_sites"]
