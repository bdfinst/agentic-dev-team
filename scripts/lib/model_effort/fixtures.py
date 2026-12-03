"""Find the fixtures an agent is graded on.

A fixture is runnable when an `evals/expected` entry names the agent and a
fixture file or directory with the same stem exists. Everything here takes
directories as arguments and does no printing.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath, PureWindowsPath

from .errors import UsageError
from .grader_config import AGENT_BLOCK_DEFAULT_GRADER, entry_grader

# A clean fixture has no expected finding: the agent passes it, or skips it when
# its own Skip rule covers the target. scripts/eval_fixture_coverage.py uses
# this rule too, through `is_clean_expectation`.
EXPECTED_STATUSES_CLEAN = frozenset({"pass", "skip"})
EXPECTED_STATUS_SKIP = "skip"


class FixtureKind(StrEnum):
    FILE = "file"
    DIRECTORY = "directory"


@dataclass(frozen=True)
class ResolvedFixture:
    """A fixture to run and what its expected entry tells the trial beyond grading.

    `task` replaces the default review prompt; `{fixture}` in it is the staged
    fixture's name. `test_commands` run in the sandbox after the agent finishes,
    once `protected_paths` are restored from the pristine fixture. `rubric_points`
    are the fixture's (id, requirement) pairs for the rubric judge. `grader` is
    the `scripts/eval_graders` grader the expected entry names, default included.
    """

    stem: str
    path: Path
    kind: FixtureKind
    expected_clean: bool
    task: str | None = None
    test_commands: tuple[str, ...] = ()
    protected_paths: tuple[str, ...] = ()
    rubric_points: tuple[tuple[str, str], ...] = ()
    grader: str = AGENT_BLOCK_DEFAULT_GRADER
    # True when the agent is expected to skip the fixture, a subset of clean.
    expected_skip: bool = False


def is_clean_expectation(expectation: dict) -> bool:
    """True when one agent's expectation has no expected finding."""
    return expectation.get("expectedStatus") in EXPECTED_STATUSES_CLEAN


def agent_expectation(expected_entry: dict, agent: str) -> dict:
    """`agent`'s expectation in the entry, or {} when it is missing or not an object."""
    agents = expected_entry.get("agents")
    expectation = agents.get(agent) if isinstance(agents, dict) else None
    return expectation if isinstance(expectation, dict) else {}


def is_expected_clean(expected_entry: dict, agent: str) -> bool:
    """True when the expected entry says `agent` should report no problems."""
    expectation = agent_expectation(expected_entry, agent)
    return is_clean_expectation(expectation) or expectation.get("clean") is True


def is_expected_skip(expected_entry: dict, agent: str) -> bool:
    """True when the expected entry says `agent` should skip the fixture."""
    expectation = agent_expectation(expected_entry, agent)
    return expectation.get("expectedStatus") == EXPECTED_STATUS_SKIP


def describe_fixture(path: Path) -> tuple[str, FixtureKind]:
    """Return a fixture's stem and kind: a directory's stem is its name, a file's drops one extension."""
    if path.is_dir():
        return path.name, FixtureKind.DIRECTORY
    return path.stem, FixtureKind.FILE


STAGED_NAME_DIGEST_CHARS = 10


def staged_name(fixture: Path) -> str:
    """The name an agent sees for `fixture`: a digest of its stem, never the stem.

    A fixture's stem often says what the verdict is (`clean`, `all-criteria-met`),
    and the agent under test reads the staged name. A file keeps every dotted
    suffix after its first dot (`.adapter.ts`, `.test.ts`) because agents read
    them as the file's role, not its verdict, so a verdict word in a dotted
    suffix (`x.clean.md`) stays visible, and a role carried only by the stem
    (`x-claude.md`) is lost: state it in the content or in a suffix. Only the
    top-level name is opaque: a directory fixture's nested file names are kept,
    so they must not carry the stem. The stem stays the key in every artifact.

    The digest is unsalted: it hides the stem from an agent that cannot read the
    fixture corpus, not from one that can hash a guessed stem and compare.
    """
    stem, kind = describe_fixture(fixture)
    digest = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:STAGED_NAME_DIGEST_CHARS]
    if kind is FixtureKind.DIRECTORY:
        return digest
    return digest + "".join(fixture.suffixes)


def copy_fixture(fixture: Path, target: Path) -> None:
    """Copy a file or directory fixture to `target`, keeping symlinks inside a directory."""
    if fixture.is_dir():
        shutil.copytree(fixture, target, symlinks=True)
    else:
        shutil.copy2(fixture, target)


def stage_copy(fixture: Path, staging_dir: Path) -> Path:
    """Copy `fixture` into `staging_dir` under its opaque name, replacing a stale copy; return the path."""
    staging_dir.mkdir(parents=True, exist_ok=True)
    target = staging_dir / staged_name(fixture)
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    else:
        target.unlink(missing_ok=True)
    copy_fixture(fixture, target)
    return target


def expected_entries(agent: str, expected_dir: Path) -> dict[str, dict]:
    """Map fixture stem to its expected entry, for entries that name `agent`.

    Raises:
        UsageError: an expected file is not valid JSON.
    """
    entries = {}
    for path in sorted(expected_dir.glob("*.json")):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise UsageError(
                f"malformed expected entry {path}: {error}. Fix the JSON."
            ) from error
        if agent in entry.get("agents", {}):
            entries[path.stem] = entry
    return entries


def fixture_index(fixtures_dir: Path) -> dict[str, tuple[Path, FixtureKind]]:
    """Map stem to (path, kind) for everything in `fixtures_dir`.

    Raises:
        UsageError: `fixtures_dir` is not a directory.
    """
    if not fixtures_dir.is_dir():
        raise UsageError(
            f"fixtures directory {fixtures_dir} does not exist: run from a repo "
            "checkout that has evals/fixtures"
        )
    index = {}
    for path in sorted(fixtures_dir.iterdir()):
        stem, kind = describe_fixture(path)
        index[stem] = (path, kind)
    return index


def resolve_fixtures(
    agent: str,
    requested: list[str] | None,
    expected_dir: Path,
    fixtures_dir: Path,
) -> list[ResolvedFixture]:
    """Return the fixtures to run: `requested` stems, or every runnable one.

    Raises:
        UsageError: an expected file is malformed, the fixtures directory is
            missing, a requested stem is not runnable, or no fixture is runnable
            for the agent.
    """
    entries = expected_entries(agent, expected_dir)
    index = fixture_index(fixtures_dir)
    runnable = sorted(stem for stem in entries if stem in index)
    stems = _choose_stems(agent, requested, entries, runnable)
    return [
        _resolved(stem, index[stem], entries[stem], agent) for stem in stems
    ]


def checked_protected_paths(
    stem: str, kind: FixtureKind, declared: object
) -> tuple[str, ...]:
    """The fixture's `protectedPaths`, each a relative path that stays inside the fixture.

    Raises:
        UsageError: the value is not a list of strings; an entry is empty,
            absolute or climbs out with `..`; or a file fixture declares any.
    """
    if declared is None:
        return ()
    if not isinstance(declared, list) or not all(
        isinstance(item, str) for item in declared
    ):
        raise UsageError(
            f"fixture {stem}: `protectedPaths` must be a list of relative path strings"
        )
    if declared and kind is FixtureKind.FILE:
        raise UsageError(
            f"fixture {stem} is a single file, so it has nothing to protect: "
            "drop `protectedPaths` or make the fixture a directory"
        )
    for relative in declared:
        posix = PurePosixPath(relative)
        if (
            not relative.strip()
            or posix.is_absolute()
            or PureWindowsPath(relative).is_absolute()
            or "\\" in relative
            or ".." in posix.parts
            or posix.parts in ((), (".",))
        ):
            raise UsageError(
                f"fixture {stem}: protected path {relative!r} must be a relative "
                "path inside the fixture, with no `..`"
            )
    return tuple(declared)


def _resolved(
    stem: str, located: tuple[Path, FixtureKind], entry: dict, agent: str
) -> ResolvedFixture:
    expectation = agent_expectation(entry, agent)
    task = expectation.get("task")
    return ResolvedFixture(
        stem=stem,
        path=located[0],
        kind=located[1],
        expected_clean=is_expected_clean(entry, agent),
        expected_skip=is_expected_skip(entry, agent),
        task=task if isinstance(task, str) and task.strip() else None,
        test_commands=tuple(expectation.get("testCommands", ())),
        protected_paths=checked_protected_paths(
            stem, located[1], expectation.get("protectedPaths")
        ),
        rubric_points=tuple(
            (point["id"], point["requirement"])
            for point in expectation.get("rubricPoints", ())
        ),
        grader=entry_grader(expectation),
    )


def _choose_stems(
    agent: str,
    requested: list[str] | None,
    entries: dict[str, dict],
    runnable: list[str],
) -> list[str]:
    if requested is None:
        if not entries:
            raise UsageError(
                f"no fixtures were found for agent {agent!r}: no evals/expected entry "
                "names it. Pass --fixtures with stems from evals/expected, or choose "
                "an agent that has entries"
            )
        if not runnable:
            raise UsageError(
                f"no fixtures were found for agent {agent!r}: evals/expected entries "
                f"exist but no fixture matches: {', '.join(sorted(entries))}. "
                "Add the fixtures or fix the entry names"
            )
        return runnable
    if not requested:
        raise UsageError("--fixtures named no stems: list at least one fixture stem")
    unknown = [stem for stem in requested if stem not in runnable]
    if unknown:
        raise UsageError(
            f"unknown fixture {', '.join(unknown)} for agent {agent!r}: it needs both an "
            "evals/expected entry naming the agent and a fixture. "
            f"Valid fixtures: {', '.join(runnable) or '(none)'}"
        )
    return requested
