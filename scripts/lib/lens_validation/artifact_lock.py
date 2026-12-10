"""One writer per artifact: an exclusive sidecar lock held from planning through the final write.

The lock is an OS-level advisory lock (`flock`) on a file beside the artifact,
held on an open descriptor for the whole `with`. The kernel drops it when the
holder exits, however it exits, so a killed run never blocks the resume of its
own artifact and no stale lock is ever taken over by checking and deleting.
The file also records the holder's process ID, for the refusal message only;
the lock file's content never decides who holds it.

Windows has no `flock`; there the same exclusivity comes from `msvcrt.locking`
on the first byte.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from model_effort.errors import UsageError

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
    import msvcrt

LOCK_SUFFIX = ".lock"
LOCK_MODE = 0o644
# A lock file deleted by its previous holder between this run's open and its
# lock names a dead inode; reopen until the locked inode is the one on disk.
ACQUIRE_ATTEMPTS = 3
LOCKED_BYTES = 1


@contextmanager
def artifact_lock(artifact: Path) -> Iterator[None]:
    """Hold `<artifact>.lock` for the `with`, and release it on every exit path.

    Raises:
        UsageError: another running process holds the lock, or it cannot be created.
    """
    lock = artifact.with_name(artifact.name + LOCK_SUFFIX)
    descriptor = _acquire(lock)
    try:
        yield
    finally:
        _release(lock, descriptor)


def _acquire(lock: Path) -> int:
    for _attempt in range(ACQUIRE_ATTEMPTS):
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_RDWR, LOCK_MODE)
        except OSError as error:
            raise UsageError(f"cannot create the lock {lock}: {error}") from error
        if not _try_lock(descriptor):
            holder = _recorded_holder(descriptor)
            os.close(descriptor)
            raise _held(lock, holder)
        try:
            if _is_current_file(lock, descriptor):
                _record_holder(descriptor)
                return descriptor
        except BaseException:
            # Closing the descriptor drops the lock, so a failed acquire never
            # leaves this process holding it.
            os.close(descriptor)
            raise
        os.close(descriptor)
    raise UsageError(f"cannot take the lock {lock}: it kept being replaced")


def _release(lock: Path, descriptor: int) -> None:
    # Unlink while still locked so no waiter can lock a file this run deletes.
    # Windows refuses to delete an open file, so it unlinks after the close.
    if fcntl is not None:
        with suppress(OSError):
            lock.unlink(missing_ok=True)
    os.close(descriptor)
    if fcntl is None:
        with suppress(OSError):
            lock.unlink(missing_ok=True)


def _try_lock(descriptor: int) -> bool:
    try:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, LOCKED_BYTES)
    except OSError:
        return False
    return True


def _is_current_file(lock: Path, descriptor: int) -> bool:
    try:
        return os.path.samestat(os.fstat(descriptor), os.stat(lock))
    except FileNotFoundError:
        return False


def _record_holder(descriptor: int) -> None:
    os.ftruncate(descriptor, 0)
    os.write(descriptor, str(os.getpid()).encode("ascii"))


def _recorded_holder(descriptor: int) -> str:
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        return os.read(descriptor, 32).decode("ascii").strip() or "unknown"
    except (OSError, UnicodeDecodeError):
        return "unknown"


def _held(lock: Path, holder: str) -> UsageError:
    return UsageError(
        f"another run (process {holder}) holds {lock}: wait for it to finish"
    )
