"""Hook tests share one process, so a rule ID a test queues with
`hook_runner.queue_fail_open` must not reach the next test."""

from __future__ import annotations

import sys

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import hook_runner  # type: ignore[import-not-found]


@pytest.fixture(autouse=True)
def _empty_fail_open_queue():
    hook_runner._queued.clear()
    yield
    hook_runner._queued.clear()
