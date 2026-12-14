"""Make one module fail to import, for tests of fail-closed import fallbacks.

Two failures a shipped script must survive:

- `MISSING`: the import raises `ImportError`, as for a module that is absent.
- `RAISES`: the import raises `RuntimeError` while the module body runs, as for
  a module that is present but broken. A fallback that catches only
  `ImportError` lets this one escape.

`prelude(name, failure)` is source for a `python3 -c` runner that makes `name`
fail this way before it runs a script with `runpy`. `RaisingFinder` does the
same inside the test process, through `sys.meta_path`.
"""

from __future__ import annotations

import importlib.abc
import importlib.util
from pathlib import Path

MISSING = "missing"
RAISES = "raises"
FAILURES = (MISSING, RAISES)

#: The message of the `RuntimeError` a `RAISES` module raises.
RAISE_MESSAGE = "module body failed"


class _RaisingLoader(importlib.abc.Loader):
    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raise RuntimeError(RAISE_MESSAGE)


class RaisingFinder(importlib.abc.MetaPathFinder):
    """A finder that makes importing `name` raise `RuntimeError`. Put it first
    on `sys.meta_path`, and take `name` out of `sys.modules`."""

    def __init__(self, name: str) -> None:
        self._name = name

    def find_spec(self, fullname, path, target=None):
        if fullname != self._name:
            return None
        return importlib.util.spec_from_loader(fullname, _RaisingLoader())


def prelude(name: str, failure: str) -> str:
    """Runner source that makes `name` fail to import the way `failure` says."""
    if failure == MISSING:
        return f"import sys\nsys.modules[{name!r}] = None\n"
    assert failure == RAISES, failure
    return (
        "import sys\n"
        f"sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})\n"
        "import unimportable_module\n"
        f"sys.meta_path.insert(0, unimportable_module.RaisingFinder({name!r}))\n"
    )
