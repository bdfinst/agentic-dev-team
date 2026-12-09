"""The lens-validation tests' fixtures; the corpus builder lives in `lens_world`."""

from __future__ import annotations

from pathlib import Path

import pytest
from lens_world import LensWorld, build_world


@pytest.fixture
def lens_world(tmp_path: Path) -> LensWorld:
    return build_world(tmp_path)
