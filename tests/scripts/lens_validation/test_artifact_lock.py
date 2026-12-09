"""The artifact lock releases only a lock this process still owns."""

from __future__ import annotations

import os

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
from lens_validation.artifact_lock import LOCK_SUFFIX, artifact_lock

OTHER_PID = os.getpid() + 1


def test_the_lock_exists_while_held_and_is_gone_after(tmp_path):
    artifact = tmp_path / "run.json"
    lock = tmp_path / ("run.json" + LOCK_SUFFIX)

    with artifact_lock(artifact):
        assert lock.read_text(encoding="utf-8") == str(os.getpid())

    assert not lock.exists()


def test_a_lock_another_process_took_over_is_not_removed(tmp_path):
    artifact = tmp_path / "run.json"
    lock = tmp_path / ("run.json" + LOCK_SUFFIX)

    with artifact_lock(artifact):
        lock.write_text(str(OTHER_PID), encoding="utf-8")

    assert lock.read_text(encoding="utf-8") == str(OTHER_PID)
