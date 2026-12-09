"""The lens-validation tests' fixtures; the corpus builder lives in `lens_world`."""

from __future__ import annotations

import signal
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from ab_signals import TERMINATION_SIGNALS, note_signal
from lens_world import LensWorld, build_world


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
