"""One writer per artifact: an exclusive sidecar lock held from planning through the final write.

The lock is a file beside the artifact, created exclusively with the holder's
process ID inside. A run killed outright leaves it behind, so a lock whose holder
is no longer running is replaced rather than refused: that is what lets the
killed run's artifact be resumed.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from model_effort.errors import UsageError

LOCK_SUFFIX = ".lock"
LOCK_MODE = 0o644
ACQUIRE_ATTEMPTS = 2
WINDOWS_OS_NAME = "nt"
# Signal 0 sends nothing: `os.kill` only checks that the process exists.
EXISTENCE_CHECK_SIGNAL = 0


@contextmanager
def artifact_lock(artifact: Path) -> Iterator[None]:
    """Hold `<artifact>.lock` for the `with`, and release it on every exit path.

    Raises:
        UsageError: another running process holds the lock, or it cannot be created.
    """
    lock = artifact.with_name(artifact.name + LOCK_SUFFIX)
    _acquire(lock)
    try:
        yield
    finally:
        _release(lock)


def _acquire(lock: Path) -> None:
    for _attempt in range(ACQUIRE_ATTEMPTS):
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, LOCK_MODE)
        except FileExistsError:
            if _held_by_running_process(lock):
                raise _held(lock) from None
            lock.unlink(missing_ok=True)
        except OSError as error:
            raise UsageError(f"cannot create the lock {lock}: {error}") from error
        else:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(str(os.getpid()))
            return
    raise _held(lock)


def _release(lock: Path) -> None:
    # Another run may have replaced a stale lock this one still thought it held;
    # remove only a lock that names this process.
    with suppress(OSError, ValueError):
        if int(lock.read_text(encoding="utf-8").strip()) == os.getpid():
            lock.unlink(missing_ok=True)


def _held(lock: Path) -> UsageError:
    return UsageError(
        f"another run holds {lock}: wait for it to finish. If no run is active, "
        "delete the lock file"
    )


def _held_by_running_process(lock: Path) -> bool:
    """True unless the lock names a process that is gone; an unreadable lock counts as held."""
    try:
        holder = int(lock.read_text(encoding="utf-8").strip())
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    if os.name == WINDOWS_OS_NAME:
        return True
    try:
        os.kill(holder, EXISTENCE_CHECK_SIGNAL)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True
