"""The lens-validation tests' fixtures; the corpus builder lives in `lens_world`."""

from __future__ import annotations

import os
import signal
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from _audit_git_repo import GIT_ENV_PREFIX
from ab_signals import TERMINATION_SIGNALS, note_signal
from lens_validation import approval
from lens_world import LensWorld, build_world


@pytest.fixture(autouse=True)
def approvals_inside_the_repo_are_under_tmp_path(tmp_path, monkeypatch):
    """A test's approvals live in a repository of its own under `tmp_path`; treat that as "the repo"."""
    monkeypatch.setattr(approval, "REPO_ROOT", tmp_path)


@pytest.fixture
def lens_world(tmp_path: Path) -> LensWorld:
    return build_world(tmp_path)


@pytest.fixture
def harmless_termination_signals():
    """Swap in a no-op SIGTERM/SIGHUP handler so a signal a test sends cannot end pytest."""
    originals = {sig: signal.signal(sig, note_signal) for sig in TERMINATION_SIGNALS}
    yield
    for sig, handler in originals.items():
        signal.signal(sig, handler)


@pytest.fixture(autouse=True)
def git_environment_of_a_hook_is_not_inherited(monkeypatch):
    """A run that checks the approval is committed shells out to git: a hook's GIT_DIR would redirect it."""
    for name in [name for name in os.environ if name.startswith(GIT_ENV_PREFIX)]:
        monkeypatch.delenv(name)
