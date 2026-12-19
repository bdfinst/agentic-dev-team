#!/usr/bin/env python3
"""Worktree helper for the /web-prototype skill.

A prototype lives on a prototype branch (`PROTO_PREFIX` + name, from
`hooks/lib/proto_branch.py`) in its own git worktree at
`../<repo>-proto-<name>`, a sibling of the main checkout, so a developer keeps
working in the main checkout meanwhile. This script never fetches and never
switches the branch of an existing checkout. Only `remove` deletes one: a
clean prototype worktree, never the main checkout.

Usage:
    web_prototype_worktree.py status <name> [--repo DIR]
    web_prototype_worktree.py create <name> [--repo DIR]
    web_prototype_worktree.py where  [--repo DIR]
    web_prototype_worktree.py list   [--repo DIR]
    web_prototype_worktree.py remove <name> [--repo DIR]

`--repo` is any directory of the repository (default: the current directory).
Each command prints one JSON object on stdout and exits 0. A refusal (bad name
or usage, blocked target, dirty or busy worktree) or a git or file-system
failure prints a message on stderr, nothing on stdout, and exits 1. Only `-h`
prints usage on stdout instead. POSIX only; Windows exits 1 with "not supported
yet" before it reads anything. A name has at most 64 characters.

`status` and `create` report one of these states:
    new      no prototype branch; `create` adds the branch and worktree
             from `base`, the local default branch
    resume   the branch exists; `worktree` is `present`, or `missing` when
             `create` will add one for it; when present, `install` is the
             dev-server script's install marker: complete, incomplete, or
             not run
    blocked  the target directory holds something else, the branch is
             checked out in the main checkout, its worktree is locked but
             gone, its gone worktree's directory is back (git worktree
             prune clears that), another branch's name keeps git from
             creating it, there is no local default branch to start from,
             or a dev server started in the gone worktree still runs;
             `reason` names the directory or branch and what to do

A worktree in which a rebase or bisect runs, detached or still on its
branch, makes `status`, `create`, and `where` add `in_progress` (rebase or
bisect), and `remove` refuses until it ends; one that the operation detached
counts as on the branch it left. A worktree whose directory is gone counts as
missing. `create` then clears only that worktree's registration, never
another's; when the worktree was mid-operation, that drops the operation's
state, and `create` reports it as `discarded` (rebase or bisect). Creates run
one at a time per repository: a second one refuses while the first runs.

`remove` holds the dev-server script's worktree lock while it checks and
removes, so it refuses while a start, stop, find, or install runs there. It
lists at most `MAX_LISTED_FILES` paths, then a count. It
refuses while the worktree has any uncommitted change or any ignored
file outside a wholly ignored directory named in `REGENERATED_DIRS`, at any
depth (it lists the paths: `git worktree remove` would delete an ignored
`.env.local` for good), or
while its dev server process still lives, or live processes remain in the
group of one that exited. It checks the files last, just before git removes
the worktree: a file written in that moment is not listed, and git deletes
it if it is ignored. It keeps the branch and prints the command that
restores the worktree.

Limits: a bare main repository is not supported. Git older than 2.36 lacks
`worktree list -z`; the script then reads the newline form, which cannot hold a
path that contains a newline. A worktree with initialized submodules cannot be
removed: git refuses, and the script relays its message. Each git command
times out after `GIT_TIMEOUT_S` seconds, except `git worktree add` and
`git worktree remove`, which run to the end: a kill midway leaves a half-made
worktree.

Stdlib-only. See docs/python-hook-contract.md.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import shlex
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _lib in (_HERE.parent / "hooks" / "lib", _HERE):
    if str(_lib) not in sys.path:
        sys.path.insert(0, str(_lib))

import web_prototype_server as server
from proto_branch import HEADS_PREFIX, PROTO_PREFIX  # type: ignore[import-not-found]

EXIT_OK = 0
EXIT_REFUSED = 1

#: A prototype name: lower-case letters and digits in hyphen-separated words.
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

#: The longest name: `<repo>-proto-<name>` must fit one 255-byte path segment.
MAX_NAME_LENGTH = 64

#: Directory names an install or a build fills again, so `remove` may delete
#: them when the ignore rules ignore the whole directory. Any other ignored
#: path blocks the removal.
REGENERATED_DIRS = frozenset(
    {
        ".angular",
        ".cache",
        ".next",
        ".nuxt",
        ".parcel-cache",
        ".svelte-kit",
        ".turbo",
        ".vite",
        "build",
        "coverage",
        "dist",
        "node_modules",
        "out",
    }
)

#: The worktree directory's name: `<repo>-proto-<name>`.
WORKTREE_INFIX = "-proto-"

#: Default branch names tried, in order, when `origin/HEAD` names none.
FALLBACK_DEFAULT_BRANCHES = ("main", "master")


class Refused(Exception):
    """A refusal or failure with a message fit to show the user as is."""


# --- git -------------------------------------------------------------------


GIT_TIMEOUT_S = server.GIT_TIMEOUT_S


def git(
    checkout: Path,
    *args: str,
    check: bool = True,
    timeout_s: float | None = GIT_TIMEOUT_S,
) -> subprocess.CompletedProcess:
    """Run one git command in `checkout`. With `check`, a non-zero exit raises
    `Refused` carrying git's own message; a command that runs past
    `timeout_s` always does. `None` waits for git to finish: for the commands
    that add or remove a worktree, which a kill midway leaves half done."""
    try:
        result = subprocess.run(
            ["git", "-C", str(checkout), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as err:
        raise Refused(f"git {args[0]} timed out after {timeout_s} s") from err
    if check and result.returncode != 0:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise Refused(f"git {args[0]} failed: {detail}")
    return result


def branch_exists(checkout: Path, branch: str) -> bool:
    return (
        git(
            checkout,
            "show-ref",
            "--verify",
            "--quiet",
            HEADS_PREFIX + branch,
            check=False,
        ).returncode
        == 0
    )


# --- worktree list -----------------------------------------------------------


def prototype_name_of(branch: str | None) -> str | None:
    """The prototype name a branch carries, or None for any other branch."""
    if branch and branch.startswith(PROTO_PREFIX):
        return branch.removeprefix(PROTO_PREFIX)
    return None


def _exists(path: Path) -> bool:
    """True when anything is at `path`, a dangling symlink included."""
    return os.path.lexists(path)


class Operation(str, Enum):
    """An unfinished git operation whose state lives in a worktree's git dir;
    written to JSON as the plain value."""

    REBASE = "rebase"
    BISECT = "bisect"
    AM = "am"  # git am keeps its state in rebase-apply, marked by `applying`

    @property
    def described(self) -> str:
        """The operation with its article, for a message."""
        return f"an {self.value}" if self is Operation.AM else f"a {self.value}"


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str | None  # without refs/heads/; None when detached or bare
    bare: bool = False
    prunable: bool = False  # registered, but its directory is gone
    locked: bool = False
    operation: Operation | None = None  # a rebase or bisect not yet ended

    @property
    def missing(self) -> bool:
        """Registered, but its directory is gone. Git does not mark a locked
        worktree prunable, so the directory itself is checked too."""
        return self.prunable or not self.path.is_dir()

    @property
    def prototype_name(self) -> str | None:
        """The prototype name when this worktree holds a prototype branch."""
        return prototype_name_of(self.branch)


def parse_worktree_list(text: str, separator: str) -> list[Worktree]:
    """Parse `git worktree list --porcelain` output; `separator` is NUL for
    the `-z` form and a newline otherwise. A blank field ends a record."""
    records: list[Worktree] = []
    fields: dict[str, str] = {}

    def flush() -> None:
        if "worktree" in fields:
            branch = fields.get("branch")
            records.append(
                Worktree(
                    path=Path(fields["worktree"]),
                    branch=branch.removeprefix(HEADS_PREFIX) if branch else None,
                    bare="bare" in fields,
                    prunable="prunable" in fields,
                    locked="locked" in fields,
                )
            )
        fields.clear()

    for line in text.split(separator):
        if not line:
            flush()
            continue
        key, _, value = line.partition(" ")
        fields[key] = value
    flush()
    return records


def worktrees(checkout: Path) -> list[Worktree]:
    """Every worktree of the repository; the main worktree comes first. Each
    carries the rebase or bisect still running in it, and one that the
    operation detached counts as on the branch it left."""
    result = git(checkout, "worktree", "list", "--porcelain", "-z", check=False)
    if result.returncode == 0:
        found = parse_worktree_list(result.stdout, "\0")
    else:
        result = git(checkout, "worktree", "list", "--porcelain")
        found = parse_worktree_list(result.stdout, "\n")
    admin_dir_by_path = _admin_dirs(checkout)
    return [_with_operation(w, admin_dir_by_path, checkout) for w in found]


def _with_operation(
    worktree: Worktree, admin_dir_by_path: dict[Path, Path], checkout: Path
) -> Worktree:
    """`worktree` with the operation that runs in it. A bisect can leave HEAD
    on a branch (`--no-checkout`, or a checkout during it), so a worktree on a
    branch is read too."""
    if worktree.bare:
        return worktree
    git_dir = admin_dir_by_path.get(_resolved(worktree.path))
    if git_dir is not None:  # a linked worktree, present or gone
        left, operation = _operation_in(git_dir, checkout)
    elif not worktree.missing:  # the main worktree
        left, operation = operation_branch(worktree.path)
    else:
        return worktree
    return dataclasses.replace(
        worktree, branch=worktree.branch or left, operation=operation
    )


_resolved = server.resolved


def _admin_dirs(checkout: Path) -> dict[Path, Path]:
    """Each linked worktree's path -> its admin dir `<common>/worktrees/<id>`,
    read from the `gitdir` file git keeps there, which names `<path>/.git`,
    absolute or (with `worktree.useRelativePaths`) relative to the admin dir."""
    result = git(checkout, "rev-parse", "--git-common-dir", check=False)
    if result.returncode != 0:
        return {}
    common = _resolved(checkout / result.stdout.strip())
    admin_dir_by_path: dict[Path, Path] = {}
    try:
        admin_dirs = list((common / "worktrees").iterdir())
    except OSError:
        return {}
    for admin_dir in admin_dirs:
        pointer = _read_text(admin_dir / "gitdir")
        if pointer:
            admin_dir_by_path[_resolved((admin_dir / pointer).parent)] = admin_dir
    return admin_dir_by_path


#: Where a rebase records the branch it detached, under a worktree's git dir.
_REBASE_HEAD_NAMES = ("rebase-merge/head-name", "rebase-apply/head-name")


def operation_branch(path: Path) -> tuple[str | None, Operation | None]:
    """The rebase or bisect that runs in `path` and the branch it started
    from; (None, None) when none runs, and a None branch when it started on
    no branch."""
    result = git(path, "rev-parse", "--git-dir", check=False)
    if result.returncode != 0:
        return None, None
    return _operation_in(_resolved(path / result.stdout.strip()), path)


#: The directories a rebase keeps under a worktree's git dir while it runs.
_REBASE_DIRS = ("rebase-merge", "rebase-apply")


def _operation_in(git_dir: Path, checkout: Path) -> tuple[str | None, Operation | None]:
    """`operation_branch` for the worktree whose git dir is `git_dir`; `checkout`
    is any checkout of the repository, to check that a branch exists."""
    for head_name in _REBASE_HEAD_NAMES:
        head = _read_text(git_dir / head_name)
        if head and head.startswith(HEADS_PREFIX):
            return head.removeprefix(HEADS_PREFIX), Operation.REBASE
    if (git_dir / "rebase-apply" / "applying").exists():
        return None, Operation.AM
    if any((git_dir / rebase_dir).is_dir() for rebase_dir in _REBASE_DIRS):
        return None, Operation.REBASE
    start = _read_text(git_dir / "BISECT_START")
    if start is None:
        return None, None
    start_branch = start.removeprefix(HEADS_PREFIX)
    if start_branch and branch_exists(checkout, start_branch):
        return start_branch, Operation.BISECT
    return None, Operation.BISECT  # started on a commit, not a branch


def _read_text(file: Path) -> str | None:
    try:
        return file.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None


@dataclass(frozen=True)
class Repo:
    """The repository as seen from any of its checkouts."""

    main: Worktree
    all: list[Worktree]

    @property
    def linked(self) -> list[Worktree]:
        return self.all[1:]

    def target(self, name: str) -> Path:
        """Where the worktree for prototype `name` goes."""
        return self.main.path.parent / f"{self.main.path.name}{WORKTREE_INFIX}{name}"

    def holding(self, branch: str) -> Worktree | None:
        return next((w for w in self.all if w.branch == branch), None)

    def at(self, path: Path) -> Worktree | None:
        return next((w for w in self.all if _same_path(w.path, path)), None)


def _same_path(a: Path, b: Path) -> bool:
    return _resolved(a) == _resolved(b)


def load_repo(checkout: Path) -> Repo:
    if git(checkout, "rev-parse", "--git-dir", check=False).returncode != 0:
        raise Refused(f"not a git repository: {checkout}")
    found = worktrees(checkout)
    if not found or found[0].bare:
        raise Refused("a bare main repository is not supported")
    return Repo(main=found[0], all=found)


# --- names -------------------------------------------------------------------


def suggest_name(name: str) -> str:
    """The kebab-case form of `name`: lower case, each run of other characters
    one hyphen, no hyphen at either end. Empty when nothing usable is left."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def check_name(name: str) -> None:
    if len(name) > MAX_NAME_LENGTH:
        raise Refused(
            f"invalid prototype name: at most {MAX_NAME_LENGTH} characters, "
            f"not {len(name)}"
        )
    if NAME_PATTERN.fullmatch(name):
        return
    message = (
        f"invalid prototype name {name!r}: use lower-case letters and digits "
        "in words joined by single hyphens"
    )
    suggestion = suggest_name(name)
    if suggestion:
        message += f'; try "{suggestion}"'
    raise Refused(message)


# --- status and create -------------------------------------------------------


def default_branch(checkout: Path) -> str:
    """The local default branch: the one `origin/HEAD` names, else `main`,
    else `master`. Never fetches."""
    candidates: list[str] = []
    result = git(
        checkout, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", check=False
    )
    if result.returncode == 0:
        candidates.append(result.stdout.strip().removeprefix("refs/remotes/origin/"))
    candidates.extend(FALLBACK_DEFAULT_BRANCHES)
    for name in candidates:
        if branch_exists(checkout, name):
            return name
    raise Refused(
        "no local default branch: tried "
        + ", ".join(dict.fromkeys(candidates))
        + "; create one, or set origin/HEAD"
    )


def install_status(path: Path) -> str:
    state = server.install_state(server.paths(path), path)
    return state.value if state else server.INSTALL_NOT_RUN


class State(str, Enum):
    """What `create` would do; written to JSON as the plain value."""

    NEW = "new"  # make the branch and the worktree
    RESUME = "resume"  # the branch exists; the worktree is present or is added
    BLOCKED = "blocked"  # create would refuse, for the report's `reason`


class WorktreePresence(str, Enum):
    """Whether a prototype branch's worktree is on disk."""

    PRESENT = "present"
    MISSING = "missing"  # create adds it


@dataclass(frozen=True)
class Assessment:
    """What `create` would do for one prototype: `status` reports it, and
    `create` acts on it, so the two cannot disagree."""

    name: str
    branch: str
    path: Path
    state: State
    reason: str | None = None  # BLOCKED: what blocks it and what to do
    base: str | None = None  # NEW: the branch the prototype starts from
    worktree: WorktreePresence | None = None  # RESUME
    install: str | None = None  # RESUME with the worktree present
    in_progress: Operation | None = None  # RESUME: a rebase or bisect there

    def to_report(self) -> dict:
        """The JSON report: every field that is set, enums as plain values."""
        report = {
            "name": self.name,
            "branch": self.branch,
            "path": str(self.path),
            "state": self.state.value,
        }
        for key in ("reason", "base", "worktree", "install", "in_progress"):
            value = getattr(self, key)
            if value is not None:
                report[key] = value.value if isinstance(value, Enum) else value
        return report


def status(repo_dir: Path, name: str) -> dict:
    """What `create` would do for prototype `name`, without changing anything."""
    check_name(name)
    return _assess(load_repo(repo_dir), repo_dir, name).to_report()


def _assess(repo: Repo, repo_dir: Path, name: str) -> Assessment:
    branch = PROTO_PREFIX + name
    target = repo.target(name)

    def blocked(reason: str) -> Assessment:
        return Assessment(name, branch, target, State.BLOCKED, reason=reason)

    holder = repo.holding(branch)
    if holder is not None and holder is repo.main:
        return blocked(
            f"{branch} is checked out in the main checkout at "
            f"{repo.main.path}; switch that checkout to another branch first"
        )
    if holder is not None and holder.missing and holder.locked:
        return blocked(
            f"the worktree of {branch} at {holder.path} is gone but locked; run "
            f"git worktree unlock {shlex.quote(str(holder.path))}, then create again"
        )
    if holder is not None and not holder.missing:
        return Assessment(
            name,
            branch,
            holder.path,
            State.RESUME,
            worktree=WorktreePresence.PRESENT,
            install=install_status(holder.path),
            in_progress=holder.operation,
        )
    reason = _target_blocked_reason(repo, target, holder)
    if reason is None and holder is not None:
        reason = _live_server_of_gone(repo_dir, holder)
    if reason:
        return blocked(reason)
    branch_is_there = branch_exists(repo_dir, branch)
    if holder is not None and not branch_is_there:
        return blocked(
            f"{holder.path} is still registered for {branch}, which no longer "
            "exists; run git worktree prune, then create again"
        )
    if branch_is_there:
        return Assessment(
            name,
            branch,
            target,
            State.RESUME,
            worktree=WorktreePresence.MISSING,
            # create discards an unfinished operation with the registration
            in_progress=holder.operation if holder is not None else None,
        )
    clash = _ref_clash(repo_dir, branch)
    if clash:
        return blocked(clash)
    try:
        base = default_branch(repo_dir)
    except Refused as err:
        return blocked(str(err))
    return Assessment(name, branch, target, State.NEW, base=base)


def _ref_clash(checkout: Path, branch: str) -> str | None:
    """Why git cannot create `branch`, or None: an existing branch that is a
    prefix of its name or lies under it (the branch name plus `/x`)."""
    parts = branch.split("/")
    for depth in range(1, len(parts)):
        prefix = "/".join(parts[:depth])
        if branch_exists(checkout, prefix):
            return f"branch {prefix} exists, so git cannot create {branch}"
    under = git(
        checkout,
        "for-each-ref",
        "--count=1",
        "--format=%(refname:short)",
        f"{HEADS_PREFIX}{branch}/",
    ).stdout.strip()
    if under:
        return f"branch {under} exists, so git cannot create {branch}"
    return None


def _target_blocked_reason(
    repo: Repo, target: Path, registration: Worktree | None
) -> str | None:
    """Why `target` cannot take the worktree, or None when it is free. A
    registration of the same branch at `target`, its directory gone, does not count; one
    elsewhere whose directory is back blocks, as git cannot remove it."""
    if (
        registration is not None
        and not _same_path(registration.path, target)
        and _exists(registration.path)
    ):
        return (
            f"{registration.path} is registered as the worktree of {registration.branch} but "
            "holds no worktree; run git worktree prune, then create again"
        )
    if registration is not None and _same_path(registration.path, target):
        free = not _exists(target)
        return None if free else _target_taken_message(target)
    if _exists(target):
        return _target_taken_message(target)
    registered = repo.at(target)
    if registered is not None and registered.locked:
        return (
            f"{target} is still registered, and locked, as the worktree of "
            f"{registered.branch or 'a detached HEAD'}, though it is gone; run "
            f"git worktree unlock {shlex.quote(str(target))}, then git worktree "
            "prune, or run create with another name"
        )
    if registered is not None:
        return (
            f"{target} is still registered as the worktree of "
            f"{registered.branch or 'a detached HEAD'}, though it is gone; run "
            f"git worktree prune, or run create with another name"
        )
    return None


def _target_taken_message(target: Path) -> str:
    return (
        f"{target} already exists and is not this prototype's worktree; "
        "move it away, or run create with another name"
    )


def create(repo_dir: Path, name: str) -> dict:
    """Add the worktree for prototype `name`: a new prototype branch from
    the local default branch, or a worktree for the existing branch."""
    check_name(name)
    load_repo(repo_dir)  # a bare or missing repository refuses before any write
    with server.create_lock(server.paths(repo_dir)):
        return _create_locked(load_repo(repo_dir), repo_dir, name)


def _create_locked(repo: Repo, repo_dir: Path, name: str) -> dict:
    plan = _assess(repo, repo_dir, name)
    if plan.state is State.BLOCKED:
        raise Refused(str(plan.reason))
    if plan.worktree is WorktreePresence.PRESENT:
        return plan.to_report()
    discarded = None
    if plan.state is State.NEW:
        git(
            repo_dir,
            "worktree",
            "add",
            "-q",
            "-b",
            plan.branch,
            str(plan.path),
            HEADS_PREFIX + str(plan.base),
            timeout_s=None,
        )
    else:
        registration = repo.holding(plan.branch)
        if registration is None:
            git(
                repo_dir,
                "worktree",
                "add",
                "-q",
                str(plan.path),
                plan.branch,
                timeout_s=None,
            )
        else:
            replace_gone_registration(repo_dir, registration, plan.path)
            # the registration took the operation's state with it
            discarded = plan.in_progress
    added = dataclasses.replace(
        plan,
        worktree=WorktreePresence.PRESENT,
        install=install_status(plan.path),
        in_progress=None,
    )
    report = {**added.to_report(), "created": True}
    if discarded:
        report["discarded"] = discarded.value
    return report


def _paths_of_gone(repo_dir: Path, registration: Worktree) -> server.Paths | None:
    """The dev-server script's paths for a worktree whose directory is gone,
    from its admin dir (git cannot run there), or None when there is none."""
    admin_dir = _admin_dirs(repo_dir).get(_resolved(registration.path))
    return server.paths_in(admin_dir, admin_dir.parent.parent) if admin_dir else None


def _live_server_of_gone(repo_dir: Path, registration: Worktree) -> str | None:
    """Why the gone worktree cannot be replaced yet: its dev server, started
    before the directory went, still runs. Its state goes with the
    registration, so nothing could find or stop it afterwards."""
    gone_paths = _paths_of_gone(repo_dir, registration)
    live = server.surviving_group(gone_paths, server.Runtime()) if gone_paths else None
    if live is None:
        return None
    if live.leader_exited:
        return (
            f"the directory {registration.path} is gone, and "
            f"{server.orphaned_group_advice(live.pgid)}, then create again"
        )
    return (
        f"the dev server started in {registration.path} (process group "
        f"{live.pgid}) still runs though the directory is gone; end it with "
        f"kill -- -{live.pgid}, then create again"
    )


def replace_gone_registration(
    repo_dir: Path, registration: Worktree, target: Path
) -> None:
    """Check the registration is still the gone one, then remove only it and
    add the worktree at `target`. Removing it drops any rebase or bisect
    state it held, so a failed add says so."""
    branch = registration.branch or ""
    # Read again: the create lock keeps other creates out, but not a git
    # worktree prune or move run by hand since create looked.
    current = load_repo(repo_dir).holding(branch)
    if (
        current is None
        or not _same_path(current.path, registration.path)
        or not current.missing
    ):
        raise Refused(
            f"the worktree of {registration.branch} changed while create ran; "
            "run status again"
        )
    git(repo_dir, "worktree", "remove", str(registration.path), timeout_s=None)
    try:
        git(repo_dir, "worktree", "add", "-q", str(target), branch, timeout_s=None)
    except Refused as err:
        dropped = (
            f"; the {current.operation.value} in progress there was dropped"
            if current.operation
            else ""
        )
        raise Refused(
            f"{err}\nThe gone worktree's registration was removed{dropped}. "
            f"Retry with: {restore_command(target, branch)}"
        ) from err


# --- where, list, remove -----------------------------------------------------


def where(repo_dir: Path) -> dict:
    """Whether `repo_dir` is in the main checkout, a prototype worktree, or
    another linked worktree."""
    load_repo(repo_dir)
    git_dir, common_dir = (
        _resolved(repo_dir / line)
        for line in git(
            repo_dir, "rev-parse", "--git-dir", "--git-common-dir"
        ).stdout.splitlines()
    )
    top = Path(git(repo_dir, "rev-parse", "--show-toplevel").stdout.strip())
    head = git(repo_dir, "symbolic-ref", "--quiet", "HEAD", check=False)
    branch = (
        head.stdout.strip().removeprefix(HEADS_PREFIX) if head.returncode == 0 else None
    )
    left, operation = operation_branch(repo_dir)
    branch = branch or left
    report = {"path": str(top), "branch": branch}
    if operation:
        report["in_progress"] = operation.value
    if git_dir == common_dir:
        return {**report, "kind": "main"}
    name = prototype_name_of(branch)
    if name:
        return {**report, "kind": "prototype", "name": name}
    return {**report, "kind": "other"}


def list_prototypes(repo_dir: Path) -> dict:
    """Every linked worktree that holds a prototype branch."""
    repo = load_repo(repo_dir)
    return {
        "main": str(repo.main.path),
        "prototypes": [
            {"name": w.prototype_name, "path": str(w.path), "branch": w.branch}
            for w in repo.linked
            if w.prototype_name and not w.missing
        ],
    }


#: A porcelain v1 entry is two status codes (XY), a space, then the path.
_STATUS_CODES_WIDTH = 2
_STATUS_PATH_OFFSET = _STATUS_CODES_WIDTH + 1


def uncommitted_files(path: Path) -> list[str]:
    """Each path `git status` reports in `path`, sorted: modified, staged,
    deleted, untracked, and ignored alike. A directory the ignore rules ignore
    as a whole is one entry, never its files, and is left out when its name is
    in `REGENERATED_DIRS`; `build/release.keystore` in a tracked `build/` still
    counts."""
    out = git(
        path,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=all",
        "--ignored=matching",
    ).stdout
    fields = out.split("\0")
    files: list[str] = []
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if not entry:
            continue
        codes, name = entry[:_STATUS_CODES_WIDTH], entry[_STATUS_PATH_OFFSET:]
        if not (codes == "!!" and _is_regenerated_dir(name)):
            files.append(name)
        if "R" in codes or "C" in codes:  # its source path comes next
            index += 1
    return sorted(files)


def _is_regenerated_dir(name: str) -> bool:
    return (
        name.endswith("/") and name.rstrip("/").rsplit("/", 1)[-1] in REGENERATED_DIRS
    )


def _shown(name: str) -> str:
    """`name` as is, or JSON-quoted when it holds a control character."""
    return json.dumps(name) if any(not c.isprintable() for c in name) else name


#: How many uncommitted files a refused remove names before it gives a count.
MAX_LISTED_FILES = 20


def restore_command(path: Path, branch: str) -> str:
    return f"git worktree add {shlex.quote(str(path))} {shlex.quote(branch)}"


def remove(repo_dir: Path, name: str) -> dict:
    """Remove the worktree of prototype `name` and keep its branch."""
    check_name(name)
    repo = load_repo(repo_dir)
    branch = PROTO_PREFIX + name
    holder = _removable(repo, branch)
    server_paths = server.paths(holder.path)
    with server.worktree_lock(server_paths):
        return remove_locked(repo_dir, holder, name, server_paths)


def _removable(repo: Repo, branch: str) -> Worktree:
    """The present linked worktree holding `branch`, with no operation in
    progress, or `Refused`."""
    holder = repo.holding(branch)
    if holder is None or holder is repo.main or holder.missing:
        raise Refused(f"no worktree holds {branch}")
    if holder.operation:
        raise Refused(
            f"{holder.operation.described} is in progress in {holder.path}; finish "
            "or abort it first"
        )
    return holder


def remove_locked(
    repo_dir: Path,
    worktree_before_lock: Worktree,
    name: str,
    server_paths: server.Paths,
) -> dict:
    """The checks and the removal, under the dev-server script's worktree
    lock, so no start, stop, find, or install runs in between.
    `worktree_before_lock` is the worktree found before the lock; every check
    runs again here, the file check last, just before git removes."""
    branch = PROTO_PREFIX + name
    repo = load_repo(repo_dir)
    holder = _removable(repo, branch)
    if not _same_path(holder.path, worktree_before_lock.path):
        raise Refused(f"the worktree of {branch} moved while remove ran")
    runtime = server.Runtime()
    live = server.surviving_group(server_paths, runtime)
    if live is not None and live.leader_exited:
        raise Refused(
            f"the dev server of {holder.path} exited, but "
            f"{server.orphaned_group_advice(live.pgid)}, then remove again"
        )
    server_status, _ = server.find_server(server_paths, runtime)
    if server_status is not server.ServerStatus.NOT_RUNNING:
        raise Refused(
            f"a dev server process still lives in {holder.path} "
            f"({server_status.value}); stop it first"
        )
    dirty = uncommitted_files(holder.path)
    if dirty:
        listed = [f"  {_shown(f)}" for f in dirty[:MAX_LISTED_FILES]]
        if len(dirty) > MAX_LISTED_FILES:
            listed.append(f"  and {len(dirty) - MAX_LISTED_FILES} more")
        raise Refused(
            f"{holder.path} has uncommitted changes or ignored files; commit, "
            "move, or delete them first:\n" + "\n".join(listed)
        )
    git(repo.main.path, "worktree", "remove", str(holder.path), timeout_s=None)
    return {
        "name": name,
        "branch": branch,
        "path": str(holder.path),
        "main": str(repo.main.path),
        "restore": restore_command(holder.path, branch),
    }


# --- CLI ---------------------------------------------------------------------


#: Commands by their arguments: a prototype name, or none.
_NAMED_COMMANDS = {"status": status, "create": create, "remove": remove}
_UNNAMED_COMMANDS = {"where": where, "list": list_prototypes}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="web_prototype_worktree.py", description=__doc__
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for command, text in (
        ("status", "report what create would do"),
        ("create", "add the prototype's worktree"),
        ("remove", "remove a clean prototype worktree and keep its branch"),
    ):
        sub = commands.add_parser(command, help=text)
        sub.add_argument("name")
        sub.add_argument("--repo", type=Path, default=None)
    for command, text in (
        ("where", "report which kind of checkout this is"),
        ("list", "list the prototype worktrees"),
    ):
        commands.add_parser(command, help=text).add_argument(
            "--repo", type=Path, default=None
        )
    return parser


def _run(args: argparse.Namespace) -> dict:
    checkout = _resolved(args.repo or Path.cwd())
    if args.command in _NAMED_COMMANDS:
        return _NAMED_COMMANDS[args.command](checkout, args.name)
    return _UNNAMED_COMMANDS[args.command](checkout)


def main(argv: Sequence[str] | None = None, *, platform: str | None = None) -> int:
    if (platform or sys.platform).startswith("win"):
        print("web-prototype worktree: Windows is not supported yet", file=sys.stderr)
        return EXIT_REFUSED
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as exit_:  # argparse: 0 after -h, 2 on a usage error
        return EXIT_OK if exit_.code in (0, None) else EXIT_REFUSED
    try:
        report = _run(args)
    except (Refused, server.ScriptError, OSError) as err:
        print(f"web-prototype worktree: {err}", file=sys.stderr)
        return EXIT_REFUSED
    print(json.dumps(report))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
