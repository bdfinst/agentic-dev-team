"""The artifact lock admits one holder at a time and is never stranded by a dead one."""

from __future__ import annotations

import os
import subprocess
import sys

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import pytest
from lens_validation.artifact_lock import LOCK_SUFFIX, artifact_lock
from model_effort.errors import UsageError

HOLDER_SCRIPT = """
import sys
sys.path[:0] = sys.argv[2:]
from pathlib import Path
from lens_validation.artifact_lock import artifact_lock
with artifact_lock(Path(sys.argv[1])):
    print("held", flush=True)
    sys.stdin.read()
"""


def lock_path(artifact):
    return artifact.with_name(artifact.name + LOCK_SUFFIX)


def test_the_lock_exists_while_held_and_is_gone_after(tmp_path):
    artifact = tmp_path / "run.json"

    with artifact_lock(artifact):
        assert lock_path(artifact).read_text(encoding="utf-8") == str(os.getpid())

    assert not lock_path(artifact).exists()


def test_a_second_acquire_while_the_lock_is_held_is_refused(tmp_path):
    artifact = tmp_path / "run.json"

    with artifact_lock(artifact):
        with (
            pytest.raises(UsageError, match="another run"),
            artifact_lock(artifact),
        ):
            pytest.fail("the second holder must not enter")

        assert lock_path(artifact).exists(), "the refused run leaves the holder's lock"

    assert not lock_path(artifact).exists()


def test_a_refused_acquire_names_the_holder_where_pread_does_not_exist(
    tmp_path, monkeypatch
):
    monkeypatch.delattr(os, "pread", raising=False)
    artifact = tmp_path / "run.json"

    with (
        artifact_lock(artifact),
        pytest.raises(UsageError, match=f"process {os.getpid()}"),
        artifact_lock(artifact),
    ):
        pytest.fail("the second holder must not enter")


@pytest.mark.parametrize("left_behind", ["", "999999999", "not a pid"])
def test_a_lock_file_nobody_holds_does_not_block_whatever_it_contains(
    tmp_path, left_behind
):
    artifact = tmp_path / "run.json"
    lock_path(artifact).write_text(left_behind, encoding="utf-8")

    with artifact_lock(artifact):
        assert lock_path(artifact).read_text(encoding="utf-8") == str(os.getpid())


def test_a_lock_held_by_a_running_process_is_refused_until_that_process_dies(
    tmp_path,
):
    artifact = tmp_path / "run.json"
    holder = subprocess.Popen(
        [sys.executable, "-c", HOLDER_SCRIPT, str(artifact), *sys.path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout.readline().strip() == "held"
        with (
            pytest.raises(UsageError, match=f"process {holder.pid}"),
            artifact_lock(artifact),
        ):
            pytest.fail("the lock is held by another process")
    finally:
        holder.kill()
        holder.wait()

    with artifact_lock(artifact):
        assert lock_path(artifact).read_text(encoding="utf-8") == str(os.getpid())


def test_a_failure_after_locking_releases_the_lock_for_the_next_acquire(
    tmp_path, monkeypatch
):
    from lens_validation import artifact_lock as lock_module

    artifact = tmp_path / "run.json"

    def failing_record(_descriptor):
        raise OSError("disk full")

    monkeypatch.setattr(lock_module, "_record_holder", failing_record)
    with pytest.raises(OSError, match="disk full"), artifact_lock(artifact):
        pass
    monkeypatch.undo()

    with artifact_lock(artifact):
        assert artifact.with_name(artifact.name + LOCK_SUFFIX).exists()
