"""The shared site kernel: the types and helpers every family builds targets from."""

from __future__ import annotations

import ast
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from eval_fixture_gen_lib.mutations_code import _site_table, _targets, surface
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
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
        ("from .surface import Defect, parse_sites\n", ["Defect"]),
        (
            "from eval_fixture_gen_lib.mutations_code.surface import TableSite\n",
            ["TableSite"],
        ),
        ("from . import surface\nx = surface.SeedSpec\n", ["SeedSpec"]),
        ("from .surface import parse_sites\n", []),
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
