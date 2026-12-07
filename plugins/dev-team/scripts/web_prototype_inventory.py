#!/usr/bin/env python3
"""web_prototype_inventory.py — a deterministic inventory of what a prototype built.

Reads `<base>...HEAD` in a git repository and prints one JSON object: how many
files and lines the prototype changed, and which of those files the inventory
could not classify. For a recognised stack (React Router, Next `app/` and
`pages/`, Vue Router, Angular routes, SvelteKit `routes/`) the report also lists
routes, screens, and the flows between screens.

The parsing is heuristic and reads only the files the prototype changed; see
`lib/web_prototype_detectors.py` for what it recognises.

Exit 0 on success, exit 2 on a git or I/O error (message on stderr, nothing on
stdout). Stdlib only (ADR 0014/0015).

Library: `build_report(changed, reader)` is pure over its inputs; only `main`
and `GitReader` touch git.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Bare sibling imports, as `feature_record.py` does: `scripts/lib` is not a package.
_LIB = str(Path(__file__).resolve().parent / "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from web_prototype_detectors import (
    Reader,
    Route,
    detect_frameworks,
    extract_links,
    imported_files,
)

EXIT_OK = 0
EXIT_ERROR = 2

_SOURCE_SUFFIXES = (".tsx", ".ts", ".jsx", ".js", ".mjs", ".vue", ".svelte", ".html")


@dataclass(frozen=True)
class ChangedFile:
    path: str
    added: int
    deleted: int


@dataclass
class Report:
    base: str
    files_changed: int = 0
    loc_added: int = 0
    loc_deleted: int = 0
    loc_delta: int = 0
    stack: list[str] = field(default_factory=list)
    routes: list[dict[str, object]] = field(default_factory=list)
    screens: list[dict[str, object]] = field(default_factory=list)
    flows: list[dict[str, str]] = field(default_factory=list)
    unclassified: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _is_dynamic(segment: str) -> bool:
    return segment.startswith(":") or (
        segment.startswith("[") and segment.endswith("]")
    )


def match_route(target: str, route_paths: Iterable[str]) -> str | None:
    """The route a link target reaches, or None.

    The query string and fragment are dropped. A static route beats a dynamic
    one, and a `${...}` placeholder in the target matches a dynamic segment.
    """
    path = "/" + re.split(r"[?#]", target, maxsplit=1)[0].strip("/")
    segments = path.split("/")
    best: tuple[int, str] | None = None
    for route in route_paths:
        parts = route.split("/")
        if len(parts) != len(segments):
            continue
        dynamic = 0
        for part, segment in zip(parts, segments, strict=True):
            if _is_dynamic(part):
                dynamic += 1
            elif part != segment:
                break
        else:
            if best is None or dynamic < best[0]:
                best = (dynamic, route)
    return best[1] if best else None


def _closure(start: str, imports: dict[str, set[str]]) -> set[str]:
    """`start` and every file it reaches through imports."""
    seen = {start}
    pending = [start]
    while pending:
        for nxt in imports.get(pending.pop(), ()):
            if nxt not in seen:
                seen.add(nxt)
                pending.append(nxt)
    return seen


def build_report(base: str, changed: list[ChangedFile], reader: Reader) -> Report:
    """Summarise `changed`. Pure: every file read goes through `reader`."""
    added = sum(c.added for c in changed)
    deleted = sum(c.deleted for c in changed)
    paths = [c.path for c in changed]
    detections = detect_frameworks(paths, reader)

    routes: dict[str, Route] = {}
    for _, found in detections:
        for route in found:
            routes.setdefault(route.path, route)
    ordered = [routes[p] for p in sorted(routes)]

    sources = {p for p in paths if p.endswith(_SOURCE_SUFFIXES)}
    sources.update(r.file for r in ordered if r.file)
    texts = {p: reader.read(p) or "" for p in sorted(sources)}
    imports = {p: imported_files(p, t, reader) & sources for p, t in texts.items()}
    frameworks = [fw for fw, _ in detections]
    links = {p: extract_links(frameworks, t) for p, t in texts.items()}

    flows = set()
    for route in ordered:
        if not route.file:
            continue
        for path in _closure(route.file, imports):
            for target in links[path]:
                destination = match_route(target, routes)
                if destination and destination != route.path:
                    flows.add((route.path, destination))

    classified = {r.file for r in ordered if r.file} | {r.defined_in for r in ordered}
    return Report(
        base=base,
        files_changed=len(changed),
        loc_added=added,
        loc_deleted=deleted,
        loc_delta=added - deleted,
        stack=[fw.name for fw in frameworks],
        routes=[
            {"path": r.path, "file": r.file, "defined_in": r.defined_in}
            for r in ordered
        ],
        screens=[{"route": r.path, "file": r.file} for r in ordered],
        flows=[{"from": a, "to": b} for a, b in sorted(flows)],
        unclassified=sorted(set(paths) - classified),
    )


class GitError(Exception):
    """A git command failed; the message is git's own stderr."""


class GitReader:
    """`Reader` over a git repository, plus the git calls the CLI needs."""

    def __init__(self, repo: str) -> None:
        self._repo = repo
        self._tracked: set[str] | None = None
        self._texts: dict[str, str | None] = {}

    def _git(self, *args: str) -> str:
        try:
            result = subprocess.run(
                ["git", "-C", self._repo, "-c", "core.quotepath=off", *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            raise GitError(str(exc)) from exc
        if result.returncode != 0:
            raise GitError(result.stderr.strip() or f"git {args[0]} failed")
        return result.stdout

    def default_base(self) -> str:
        """The local default branch: `main`, else `master`."""
        for name in ("main", "master"):
            try:
                self._git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}")
            except GitError:
                continue
            return name
        raise GitError("no local default branch: neither main nor master exists")

    def changed(self, base: str) -> list[ChangedFile]:
        out = self._git("diff", "--numstat", "--no-renames", "-z", f"{base}...HEAD")
        changed = []
        for record in filter(None, out.split("\0")):
            added, deleted, path = record.split("\t", 2)
            # Binary files report "-" for both counts.
            changed.append(
                ChangedFile(
                    path,
                    int(added) if added.isdigit() else 0,
                    int(deleted) if deleted.isdigit() else 0,
                )
            )
        return changed

    def exists(self, path: str) -> bool:
        if self._tracked is None:
            listing = self._git("ls-tree", "-r", "--name-only", "-z", "HEAD")
            self._tracked = set(filter(None, listing.split("\0")))
        return path in self._tracked

    def read(self, path: str) -> str | None:
        if path not in self._texts:
            try:
                self._texts[path] = self._git("show", f"HEAD:{path}")
            except GitError:
                self._texts[path] = None
        return self._texts[path]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", default=".", help="repository to inspect (default: .)"
    )
    parser.add_argument("--base", help="base ref (default: the local main or master)")
    args = parser.parse_args(argv)

    reader = GitReader(args.repo)
    try:
        base = args.base or reader.default_base()
        report = build_report(base, reader.changed(base), reader)
    except GitError as exc:
        print(f"web_prototype_inventory: {exc}", file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps(report.to_dict(), indent=2))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
