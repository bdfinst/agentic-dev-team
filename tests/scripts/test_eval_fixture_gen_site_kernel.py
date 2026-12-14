"""The shared site kernel: the types and helpers every family builds targets from."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
from eval_fixture_gen_lib.mutations_code import _site_table, _targets, surface

MOVED_TYPES = {"Defect": _targets, "TableSite": _site_table, "SeedSpec": _site_table}


def test_the_shared_site_types_are_defined_in_the_kernel_not_in_surface():
    for name, home in MOVED_TYPES.items():
        assert getattr(home, name).__module__ == home.__name__
        # `surface` may import a type to use it, but it must not define its own.
        assert getattr(surface, name).__module__ == home.__name__


def test_no_module_imports_a_moved_type_from_surface():
    import ast
    from pathlib import Path

    importers = []
    for path in Path(surface.__file__).parent.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module == "surface":
                importers += [
                    f"{path.name}: {alias.name}"
                    for alias in node.names
                    if alias.name in MOVED_TYPES
                ]

    assert importers == []
