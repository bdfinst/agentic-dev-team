#!/usr/bin/env python3
"""impact_tests.py — select the tests a change can actually affect.

"I changed something, what does it affect?" is a mechanical question. A guess
fails it in both expensive directions: guess narrow and miss a regression,
guess wide and pay for the whole suite. This tool answers it from a per-test
coverage map.

Why coverage contexts, not pytest-testmon
-----------------------------------------
`pytest-cov` is already in requirements-dev.txt, and `--cov-context=test`
records which test executed which line. That is the per-test map testmon
would add a dependency to provide, so this adds none.

Relationship to the tree-hash cache
-----------------------------------
scripts/ci_tree_cache.py answers "has anything changed at all" and skips the
suite outright when nothing has. This answers "given that something changed,
what does it reach". Neither subsumes the other.

Safety posture — never silently narrow
--------------------------------------
Selecting a subset is only sound when the map can account for the change.
`select` REFUSES (exit 2, empty selection) rather than guessing when:

  - the map is missing, unreadable, or malformed
  - a changed file is absent from the map entirely — a new or previously
    uncovered source file has unknown reach, and "no test covers it" is
    indistinguishable from "the map predates it"
  - a changed file is itself a test file — it must run regardless, and a test
    added since the map was built has no entry at all
  - every changed file is in the map but no test covers any of them
  - with --changed-since-map: the map records no build commit, or git cannot
    diff from it. That flag adds every file changed since the map was built,
    so a test added after the build (on main or on this branch) refuses
    instead of being skipped
  - a selected test file no longer exists (the map is stale)
  - every selected test file is one the caller excludes with --exclude

Exit 2 means "run the full suite". A caller must treat any non-zero exit as
the full suite, never as an empty selection.

Two sources feed the map. Coverage contexts credit each test with the lines
it ran. Coverage credits code that runs once per process (module import,
session fixtures, cached results) to no test, or to the first test only, so
build also credits every test FILE with each repo module it imports, directly,
transitively, or through a conftest.py above it.

Known blind spot: a test that reaches a file only through a subprocess, or by
reading it as text or data, is in neither source.

Stdlib-only at read time (the build step shells out to pytest). Python 3.10+
floor. Repo-root developer tooling, not shipped with the plugin.

Usage:
    python3 scripts/impact_tests.py build --out .cache/impact-map.json
    python3 scripts/impact_tests.py select --map .cache/impact-map.json \\
        --changed plugins/dev-team/hooks/telemetry.py
    python3 scripts/impact_tests.py select --map <path> --changed-from-git
    python3 scripts/impact_tests.py locate-map   # first map that exists

Feeding the result to pytest (file granularity, the default):

    python3 scripts/impact_tests.py select --map <path> --changed-from-git \
      | xargs python3 -m pytest -q

Exact node ids need NUL separation — a parametrized id can contain spaces:

    python3 scripts/impact_tests.py select --map <path> --changed-from-git \
      --granularity test --null | xargs -0 python3 -m pytest -q
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

MAP_VERSION = 2
MAP_FILENAME = "impact-map.json"
GIT_TIMEOUT_SECONDS = 60

#: A changed test file always runs, and a test added since the map was built
#: has no entry, so the map can never prove its reach. `test_*.py` and
#: `*_test.py` are the two pytest naming conventions.
TEST_FILE_PREFIX = "test_"
TEST_FILE_INFIX = "_test."

#: Generated eval corpus: fixtures and their expected-results files. No test
#: imports them, so coverage contexts never reach them and the map can never
#: list them. The tests that read the corpus are fixed by name instead.
CORPUS_PREFIXES = ("evals/fixtures/", "evals/expected/")
CORPUS_TEST_GLOBS = (
    "tests/scripts/test_eval_fixture_*.py",
    "tests/scripts/lens_validation/test_*.py",
)

EXIT_OK = 0
EXIT_RUN_EVERYTHING = 2


class Refusal(Exception):
    """The selection cannot be proven; the caller must run the full suite."""


def _git(root: Path | None, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=None if root is None else str(root),
        capture_output=True,
        text=True,
        check=True,
        timeout=GIT_TIMEOUT_SECONDS,
    ).stdout


def _repo_root() -> Path:
    return Path(_git(None, "rev-parse", "--show-toplevel").strip()).resolve()


def shared_map_path() -> Path:
    """Where scripts/fetch_impact_map.py stores the map every worktree reads."""
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "agentic-dev-team" / MAP_FILENAME


def map_candidates(root: Path, preferred: Path | None) -> list[Path]:
    """Map locations in lookup order: explicit, this checkout's, the shared one."""
    local = root / ".cache" / MAP_FILENAME
    return [p for p in (preferred, local, shared_map_path()) if p is not None]


def is_test_path(rel: str) -> bool:
    name = Path(rel).name
    return name.startswith(TEST_FILE_PREFIX) or TEST_FILE_INFIX in name


def _table_exists(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def read_contexts(coverage_db: Path, root: Path) -> dict[str, list[str]]:
    """Map source file -> the test node ids that executed it.

    Reads coverage.py's own SQLite schema. Contexts are recorded as
    ``path::test_name|run``; the ``|run`` suffix is coverage's phase marker and
    is stripped so the result is a pytest-runnable node id.
    """
    mapping: dict[str, set[str]] = {}
    connection = sqlite3.connect(f"file:{coverage_db}?mode=ro", uri=True)
    try:
        rows: list[tuple] = []
        # Coverage stores measurements in `line_bits` under line coverage and
        # in `arc` under BRANCH coverage — never both. This repo's .coveragerc
        # sets `branch = True`, so a `line_bits`-only query returns zero rows
        # and yields a silently empty map: measured, not assumed (files: 135,
        # contexts: 23, line_bits: 0). Both tables are read and unioned so the
        # map does not depend on which mode the caller's config selected.
        for table in ("line_bits", "arc"):
            if not _table_exists(connection, table):
                continue
            rows.extend(
                connection.execute(
                    f"SELECT DISTINCT c.context, f.path "
                    f"FROM {table} t "
                    "JOIN context c ON c.id = t.context_id "
                    "JOIN file f ON f.id = t.file_id"
                ).fetchall()
            )
    finally:
        connection.close()

    # One path repeats across every test that reached it, so resolve each
    # distinct path once.
    relative: dict[str, str | None] = {}
    for context, path in rows:
        if not context:
            # The empty context is coverage recorded outside any test (import
            # time). It names no test, so it cannot select one.
            continue
        if path not in relative:
            try:
                relative[path] = str(Path(path).resolve().relative_to(root))
            except ValueError:
                # Outside the repo (site-packages). Not a change we can be
                # asked about, so it cannot affect selection.
                relative[path] = None
        rel = relative[path]
        if rel is not None:
            mapping.setdefault(rel, set()).add(context.split("|", 1)[0])
    return {path: sorted(nodes) for path, nodes in sorted(mapping.items())}


#: Source trees the map measures. Deliberately NOT `.coveragerc`'s `source`
#: list, which scopes to `plugins/dev-team/hooks` and `scripts` for the
#: informational coverage report. That list omits `plugins/dev-team/scripts`
#: and `plugins/dev-team/skills`, so a bare `--cov` yields a map with zero
#: contexts for anything living there — measured, not assumed: the first build
#: against `.coveragerc` mapped 0 files. A map that silently covers less than
#: the caller believes is the false-narrow failure this tool must never have,
#: so the targets are named here explicitly.
DEFAULT_COV_TARGETS = (
    "plugins/dev-team/hooks",
    "plugins/dev-team/scripts",
    "plugins/dev-team/skills",
    "scripts",
)


def _module_keys(rel: str) -> list[str]:
    """Dotted names a file can be imported as, under any sys.path entry."""
    parts = list(Path(rel).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return [".".join(parts[i:]) for i in range(len(parts))]


def _imported_names(rel: str, source: str) -> set[str]:
    """Dotted names a file imports. Relative imports resolve against its path."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    package = list(Path(rel).parent.parts)
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                anchor = package[: len(package) - (node.level - 1)] or [""]
                base = ".".join(p for p in [*anchor, node.module or ""] if p)
            else:
                base = node.module or ""
            if base:
                names.add(base)
            # `from pkg import mod` may name a submodule, not an attribute.
            names.update(f"{base}.{a.name}" if base else a.name for a in node.names)
    return names


def static_import_edges(
    root: Path, python_files: list[str], test_files: list[str]
) -> dict[str, set[str]]:
    """Map each repo module to the test files that import it, at any depth.

    Include-biased: a name that matches several files (two `utils.py`) credits
    all of them, because an extra selected test costs seconds and a missed one
    is a regression the hook lets through.
    """
    index: dict[str, set[str]] = {}
    for rel in python_files:
        for key in _module_keys(rel):
            index.setdefault(key, set()).add(rel)

    imports: dict[str, set[str]] = {}

    def resolved_imports(rel: str) -> set[str]:
        if rel not in imports:
            try:
                source = (root / rel).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                source = ""
            found: set[str] = set()
            for name in _imported_names(rel, source):
                found.update(index.get(name, ()))
            imports[rel] = found
        return imports[rel]

    known = set(python_files)
    edges: dict[str, set[str]] = {}
    for test in test_files:
        start = {test}
        for parent in Path(test).parents:
            conftest = str(parent / "conftest.py").removeprefix("./")
            if conftest in known:
                start.add(conftest)
        seen: set[str] = set()
        pending = list(start)
        while pending:
            rel = pending.pop()
            if rel in seen:
                continue
            seen.add(rel)
            pending.extend(resolved_imports(rel) - seen)
        for rel in seen - {test}:
            edges.setdefault(rel, set()).add(test)
    return edges


def _tracked_python_files(root: Path) -> list[str]:
    return _git(root, "ls-files", "-z", "--", "*.py").split("\0")[:-1]


def _test_files_under(python_files: list[str], pytest_args: list[str]) -> list[str]:
    """Tracked test files inside the paths pytest was given."""
    roots = [a.rstrip("/") for a in pytest_args if not a.startswith("-")]
    return [
        rel
        for rel in python_files
        if is_test_path(rel) and any(rel == r or rel.startswith(f"{r}/") for r in roots)
    ]


def build(out: Path, pytest_args: list[str], root: Path, cov_targets: list[str]) -> int:
    """Run the suite once under per-test coverage contexts and store the map."""
    env = dict(os.environ)
    data_file = out.parent / ".impact-coverage"
    out.parent.mkdir(parents=True, exist_ok=True)
    env["COVERAGE_FILE"] = str(data_file)

    cov_flags = [f"--cov={target}" for target in cov_targets]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *cov_flags,
            "--cov-context=test",
            "--cov-report=",
            "-q",
            *pytest_args,
        ],
        cwd=str(root),
        env=env,
        check=False,
    )
    if not data_file.exists():
        print(
            "impact_tests: no coverage data produced — is pytest-cov installed?",
            file=sys.stderr,
        )
        return EXIT_RUN_EVERYTHING

    mapping = read_contexts(data_file, root)
    if not mapping:
        # An empty map is never usable, and writing one would let `select`
        # refuse on every file forever while looking configured. Fail loudly.
        print(
            "impact_tests: the run produced no per-test contexts — nothing was "
            "measured under --cov, so no map was written",
            file=sys.stderr,
        )
        return EXIT_RUN_EVERYTHING
    python_files = _tracked_python_files(root)
    test_files = _test_files_under(python_files, pytest_args)
    for rel, tests in static_import_edges(root, python_files, test_files).items():
        mapping[rel] = sorted({*mapping.get(rel, []), *tests})
    out.write_text(
        json.dumps(
            {
                "version": MAP_VERSION,
                "pytest_returncode": result.returncode,
                "commit": _git(root, "rev-parse", "HEAD").strip(),
                "files": mapping,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"impact_tests: mapped {len(mapping)} source file(s) -> tests", file=sys.stderr
    )
    return EXIT_OK


def map_commit(path: Path) -> str | None:
    """The commit the map was built at, or None when the map records none."""
    try:
        commit = json.loads(path.read_text(encoding="utf-8")).get("commit")
    except (OSError, json.JSONDecodeError, AttributeError):
        return None
    return commit if isinstance(commit, str) and commit else None


def load_map(path: Path) -> dict[str, list[str]] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("version") != MAP_VERSION:
        return None
    files = payload.get("files")
    if not isinstance(files, dict):
        return None
    return {k: v for k, v in files.items() if isinstance(v, list)}


def is_corpus_path(rel: str) -> bool:
    return rel.startswith(CORPUS_PREFIXES)


def corpus_test_files(root: Path) -> list[str]:
    """The tests that read the eval corpus, as repo-relative paths."""
    return sorted(
        path.relative_to(root).as_posix()
        for pattern in CORPUS_TEST_GLOBS
        for path in root.glob(pattern)
    )


def select(
    mapping: dict[str, list[str]],
    changed: list[str],
    corpus_tests: list[str] | None = None,
) -> tuple[list[str], str]:
    """Return (test node ids, reason-if-refused).

    A non-empty reason means the caller must run the full suite: the selection
    is not trustworthy, and an empty list must never be read as "nothing to
    run". A changed corpus file selects `corpus_tests`; with none supplied it
    refuses like any unmapped file.
    """
    if not changed:
        return [], "no changed files supplied"

    selected: set[str] = set()
    for rel in changed:
        if corpus_tests and is_corpus_path(rel):
            selected.update(corpus_tests)
            continue
        if is_test_path(rel):
            return [], (
                f"{rel} is a test file — a changed or newly added test must run "
                "regardless, and the map cannot prove the reach of a test it "
                "was built before"
            )
        if rel not in mapping:
            return [], (
                f"{rel} is absent from the impact map — a new or uncovered "
                "source file has unknown reach, and that is indistinguishable "
                "from a map built before it existed"
            )
        selected.update(mapping[rel])

    if not selected:
        return [], (
            "every changed file is in the map but no test covers any of them — "
            "refusing to select nothing"
        )
    return sorted(selected), ""


def filter_test_files(
    files: list[str], exclude: set[str], root: Path
) -> tuple[list[str], str]:
    """Drop excluded test files; refuse when one is missing or none remain.

    A selected file that no longer exists means the map is stale: pytest would
    exit 4 on it, blocking a push for a reason unrelated to the change.
    """
    kept: list[str] = []
    for rel in files:
        if rel in exclude:
            continue
        if not (root / rel).is_file():
            return [], f"selected test {rel} no longer exists (map is stale)"
        kept.append(rel)
    if not kept:
        return [], "the selection holds only excluded test files"
    return kept, ""


def _changed_from_git(root: Path) -> list[str]:
    tracked = _git(root, "diff", "--name-only", "HEAD", "--").split()
    untracked = _git(root, "ls-files", "--others", "--exclude-standard").split()
    return sorted({*tracked, *untracked})


def _changed_in_range(root: Path, base: str, head: str) -> list[str]:
    """Files a commit range touches, deletions included.

    A deleted source file still selects the tests that reached it, and a
    deleted test file refuses like any changed test file. The trailing ``--``
    stops a revision that starts with ``-`` from being read as a git option.
    """
    return _git(root, "diff", "--name-only", base, head, "--").split()


def _changed_since(root: Path, commit: str) -> list[str]:
    """Files changed from the map's build commit to HEAD, via their merge base.

    The merge base keeps main's later history out when the branch forked
    before the build, and keeps it in when the branch forked after.
    """
    base = _git(root, "merge-base", commit, "HEAD").strip()
    return _changed_in_range(root, base, "HEAD")


def _collect_changed(args: argparse.Namespace, root: Path) -> list[str]:
    """Union every requested change source. Raises Refusal when one fails."""
    changed = list(args.changed)
    try:
        if args.changed_since_map:
            commit = map_commit(args.map_path)
            if commit is None:
                raise Refusal(
                    "the map records no build commit, so tests added since it "
                    "was built cannot be found"
                )
            changed.extend(_changed_since(root, commit))
        if args.changed_from_range:
            changed.extend(_changed_in_range(root, *args.changed_from_range))
        if args.changed_from_git:
            changed.extend(_changed_from_git(root))
    except (subprocess.SubprocessError, OSError) as exc:
        raise Refusal(str(exc)) from exc
    return sorted(set(changed))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="impact_tests.py",
        description="Select the tests a change can actually affect.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser("build", help="build the per-test impact map")
    build_parser.add_argument("--out", type=Path, required=True)
    build_parser.add_argument(
        "--cov",
        dest="cov_targets",
        action="append",
        default=None,
        help=(
            "source tree to measure (repeatable). Defaults to "
            f"{', '.join(DEFAULT_COV_TARGETS)} — NOT .coveragerc's narrower list."
        ),
    )
    build_parser.add_argument(
        "pytest_args", nargs="*", help="paths/args passed to pytest"
    )

    locate_parser = subparsers.add_parser(
        "locate-map",
        help=(
            "print the first map that exists: --prefer, then .cache/"
            f"{MAP_FILENAME}, then the shared copy fetch_impact_map.py stores. "
            "Exits 1 when none exists."
        ),
    )
    locate_parser.add_argument("--prefer", type=Path, default=None)

    select_parser = subparsers.add_parser(
        "select", help="print the tests a change can affect"
    )
    select_parser.add_argument("--map", dest="map_path", type=Path, required=True)
    select_parser.add_argument("--changed", nargs="*", default=[])
    select_parser.add_argument(
        "--changed-from-git",
        action="store_true",
        help="derive the changed set from the working tree",
    )
    select_parser.add_argument(
        "--changed-from-range",
        nargs=2,
        metavar=("BASE", "HEAD"),
        help=(
            "add the files changed between two revisions, such as a push "
            "range. Combine with --changed-from-git to add uncommitted edits."
        ),
    )
    select_parser.add_argument(
        "--changed-since-map",
        action="store_true",
        help=(
            "add every file changed since the commit the map was built at. "
            "Refuses when the map records no commit or git cannot reach it."
        ),
    )
    select_parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="TEST_FILE",
        help=(
            "a test file never to select (repeatable). File granularity only. "
            "Refuses when nothing else remains."
        ),
    )
    select_parser.add_argument(
        "--granularity",
        choices=("file", "test"),
        default="file",
        help=(
            "file (default): emit test FILE paths. test: emit exact node ids. "
            "File is the default deliberately — a parametrized node id can "
            "contain spaces and brackets, so a naive $(...) split corrupts it, "
            "and ids churn whenever a parametrize list changes while the file "
            "path does not. File granularity is nearly as selective and far "
            "more robust."
        ),
    )
    select_parser.add_argument(
        "--null",
        action="store_true",
        help=(
            "NUL-separate the output for `xargs -0`. Required for safe "
            "--granularity test consumption, since node ids may contain spaces."
        ),
    )
    return parser


def _refuse(reason: str) -> int:
    print(f"impact_tests: {reason} — run the full suite", file=sys.stderr)
    return EXIT_RUN_EVERYTHING


def _run_select(args: argparse.Namespace, root: Path) -> int:
    mapping = load_map(args.map_path)
    if mapping is None:
        return _refuse("no usable impact map")
    try:
        changed = _collect_changed(args, root)
    except Refusal as refusal:
        return _refuse(str(refusal))

    selected, reason = select(mapping, changed, corpus_test_files(root))
    if reason:
        return _refuse(reason)

    if args.granularity == "file":
        files = sorted({node.split("::", 1)[0] for node in selected})
        selected, reason = filter_test_files(files, set(args.exclude), root)
        if reason:
            return _refuse(reason)

    terminator = "\0" if args.null else "\n"
    sys.stdout.write(terminator.join(selected) + terminator)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        root = _repo_root()
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"impact_tests: {exc}", file=sys.stderr)
        return EXIT_RUN_EVERYTHING

    if args.command == "build":
        targets = args.cov_targets or list(DEFAULT_COV_TARGETS)
        return build(args.out, args.pytest_args, root, targets)
    if args.command == "locate-map":
        for candidate in map_candidates(root, args.prefer):
            if candidate.is_file():
                print(candidate)
                return EXIT_OK
        return 1
    return _run_select(args, root)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
