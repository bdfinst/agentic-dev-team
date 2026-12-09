"""Lens-roster coverage for the PR-time review gate.

The gate must not trust the orchestrator's own choice of which lenses to
dispatch. This module reads the branch diff once (`read_branch_diff`) and
recomputes the roster the diff requires with
`skills/code-review/scripts/required_roster.py` — the same function
`/code-review` step 3 dispatches from — so the gate can compare it with the
lenses the dispatch ledger recorded.

Every caller reads the diff through `read_branch_diff` with the same flags
and `DIFF_CONFIG_OVERRIDES`, so the roster `/code-review` step 3 prints and
the roster the gate recomputes come from the same bytes. Rename detection is
off: a renamed file counts as its deleted source plus its added destination,
so a code file renamed to `.md` is still a code change.

Lens names and dispatch-ledger agent names are the same identifiers: a lens
is the review agent of that name.

Fails closed: every failure to compute the roster returns `None`, never an
empty roster. Stdlib-only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from git_safe_diff import run_safe_git_diff
from name_status import evaluate as _evaluate_name_status

#: Git settings every roster read pins: paths arrive unquoted, so a
#: non-ASCII path still matches its lens globs.
DIFF_CONFIG_OVERRIDES = ("core.quotePath=false",)
#: Seconds one roster `git diff` may run before the read fails (closed).
DIFF_TIMEOUT_SECONDS = 60
#: Shared by every read: no rename pairs (see module docstring).
_NO_RENAMES = "--no-renames"
#: The patch is rendered the same way on every checkout: no external diff
#: driver, textconv filter, `-diff` attribute or `diff.context` setting can
#: hide the hunks the diff-signal gate reads.
_PATCH_FLAGS = [
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--text",
    "--unified=3",
    _NO_RENAMES,
]

_CODE_REVIEW_SCRIPTS = (
    Path(__file__).resolve().parents[2] / "skills" / "code-review" / "scripts"
)


class BranchDiff(NamedTuple):
    """One branch diff, as the roster needs it: paths, added paths, the
    `--numstat` lines, the patch, and the base ref the diff starts from
    (`None` when unknown)."""

    files: list[str]
    added: list[str]
    numstat: str
    patch: str
    base: str | None = None


def read_branch_diff(
    run_diff: Callable[[list[str]], str], base: str | None = None
) -> BranchDiff:
    """Read the branch diff through `run_diff(flags) -> stdout`, which runs
    `git diff <flags> <range>` and raises on any git failure. `base` is the
    ref the range starts from."""
    changes = _evaluate_name_status(
        run_diff(["--name-status", _NO_RENAMES]).splitlines()
    )
    return BranchDiff(
        files=list(dict.fromkeys(f["path"] for f in changes["files"])),
        added=list(dict.fromkeys(changes["added"])),
        numstat=run_diff(["--numstat", _NO_RENAMES]),
        patch=run_diff(_PATCH_FLAGS),
        base=base,
    )


def git_diff_runner(cwd, targets) -> Callable[[list[str]], str]:
    """A `run_diff` for `read_branch_diff`: runs `git diff <target> <flags>`
    for each of `targets` (`"<base>...HEAD"`, `"--cached"`, or `None` for
    the working tree) and joins the output. Raises `OSError` on a non-zero
    exit and `subprocess.TimeoutExpired` past `DIFF_TIMEOUT_SECONDS`."""

    def run_diff(flags: list[str]) -> str:
        out = []
        for target in targets:
            completed = run_safe_git_diff(
                flags,
                cwd=cwd,
                text=True,
                target=target,
                timeout=DIFF_TIMEOUT_SECONDS,
                config_overrides=DIFF_CONFIG_OVERRIDES,
            )
            if completed.returncode != 0:
                raise OSError(f"git diff {' '.join(flags)} failed")
            out.append(completed.stdout)
        return "".join(out)

    return run_diff


def _import_required_roster():
    """Import the roster module without leaving its directories on
    `sys.path`: in-process callers (the lane check) require it unchanged."""
    saved_path = list(sys.path)
    try:
        sys.path.append(str(_CODE_REVIEW_SCRIPTS))
        import required_roster  # type: ignore[import-not-found]
    finally:
        sys.path[:] = saved_path
    return required_roster


def roster_for(diff: BranchDiff, root: str | None) -> list[str] | None:
    """The lens roster `diff` requires, or `None` when it cannot be
    computed completely."""
    try:
        result = _import_required_roster().required_roster(
            diff.files,
            diff.added,
            diff.numstat,
            diff.patch,
            root=root,
            config_ref=diff.base,
        )
    except Exception:  # noqa: BLE001 - fail closed: no roster is not an empty roster
        return None
    if result is None or (diff.files and not result["lenses"]):
        return None
    return list(result["lenses"])


def missing_lenses(roster: list[str], dispatched_agents) -> list[str]:
    """Roster lenses with no dispatch in `dispatched_agents`, in roster
    order."""
    return [lens for lens in roster if lens not in dispatched_agents]
