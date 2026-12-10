"""The code-review lens selector, loaded by file path.

`plugins/dev-team/scripts/select_lenses.py` decides which lenses a review runs;
lens validation reads its roster. It is loaded here, not through the generic
harness, because only lens validation depends on it.
"""

from __future__ import annotations

import importlib.util
from functools import cache
from types import ModuleType

from model_effort.paths import PLUGIN_ROOT

SELECT_LENSES_PATH = PLUGIN_ROOT / "scripts" / "select_lenses.py"


@cache
def select_lenses() -> ModuleType:
    """`plugins/dev-team/scripts/select_lenses.py`, the code-review lens selector."""
    spec = importlib.util.spec_from_file_location(
        f"_lens_validation_{SELECT_LENSES_PATH.stem}", SELECT_LENSES_PATH
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {SELECT_LENSES_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
