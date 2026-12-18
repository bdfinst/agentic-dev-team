#!/usr/bin/env python3
"""web_prototype_inventory.py — a deterministic inventory of what a prototype built.

Reads `<base>...HEAD` in a git repository and prints one JSON object: how many
files and lines the prototype changed, and which of those files the inventory
could not classify. For a recognised stack (React Router, Next `app/` and
`pages/`, Vue Router, Angular routes, SvelteKit `routes/`) the report also lists
routes, screens, flows between screens, components, entities, clusters of
linked screens, and a scope check. For any other stack it reports file-level
signals only and lists every changed file as unclassified.

The parsing is heuristic and reads only the files the prototype changed (plus
the screen files its routes name); see `lib/web_prototype_detectors.py` for what
it recognises. Comments in source files are removed before parsing, so
commented-out code adds no route, link, import, type, or use. `--repo` may be
any directory inside the repository; paths are always repository-relative. The
diff ignores the user's external diff tool, textconv filters, and `-diff` or
`binary` attributes. File names that are not valid UTF-8 are not supported.
Route matching uses Next's catch-all semantics: `[...x]` takes one or more
segments (SvelteKit's rest parameter, which may take none, is read the same way).

Definitions:
- A screen is the component a route renders; there is one screen per route.
- A flow is a link from one screen (or a component it imports) to another route.
- A cluster is a set of screens connected by flows; links count in both
  directions.
- An entity is a new exported type (TypeScript `interface`, `type`, or `enum`)
  or a new JSON fixture. A type declared in a component file and used nowhere
  outside it is that component's own (for example `ButtonProps`), not an entity.
  An entity lists the screens that use it directly or through imported files; an
  isolated entity is used by no screen. A file uses a type when it names the
  type and its imports (through re-exporting barrels) reach the declaring file;
  only files the prototype changed are followed, so an unchanged barrel hides
  a use. Test, spec, story, and mock files (including top-level `test/`, `tests/`,
  `cypress/`, `e2e/`, and `playwright/` folders) declare no entities and use none. A
  component is a changed `.tsx`, `.jsx`, `.vue`, `.svelte`, or `.component.ts`
  file that is not a screen, a route file, a test, an entry point (`main.tsx`),
  a Next special file (`layout`, `loading`, `error`, `not-found`, `pages/_app`,
  `pages/_document`, ...), or a SvelteKit `+layout` or `+error` file.
- A link from a screen to its own route is not a flow.

Scope check: a prototype is over scope when it has MORE than `MAX_ROUTES`
routes, MORE than `MAX_CLUSTERS` clusters, or MORE than `MAX_ISOLATED_ENTITIES`
isolated entities. These three thresholds are UNCALIBRATED first guesses, not
measured values; revise them once real prototypes have been graduated.

Exit 0 on success, exit 2 on a git or I/O error (message on stderr, nothing on
stdout). Stdlib only (ADR 0014/0015); needs git 2.28.0 or later, the first
release with `--no-relative`.

Usage: `web_prototype_inventory.py [--repo DIR] [--base REF] [--scope]`. With
`--scope` it prints only the stack, the counts, and the scope check.

Library: `build_report(base, changed, reader)` and `scope_check(report)` are pure
over their inputs; only `main` and `GitReader` touch git.
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, NamedTuple, Protocol

# Bare sibling imports, as `feature_record.py` does: `scripts/lib` is not a package.
_LIB = str(Path(__file__).resolve().parent / "lib")
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

import web_prototype_detectors as detectors
from web_prototype_detectors import Route

EXIT_OK = 0
EXIT_ERROR = 2

# UNCALIBRATED thresholds; the scope check is over scope on a strictly greater count.
MAX_ROUTES = 3
MAX_CLUSTERS = 2
MAX_ISOLATED_ENTITIES = 2
THRESHOLDS = {
    "routes": MAX_ROUTES,
    "clusters": MAX_CLUSTERS,
    "isolated_entities": MAX_ISOLATED_ENTITIES,
}

_SOURCE_SUFFIXES = (".tsx", ".ts", ".jsx", ".js", ".mjs", ".vue", ".svelte", ".html")
_TYPE_SUFFIXES = (".ts", ".tsx", ".vue", ".svelte")
_COMPONENT_SUFFIXES = (".tsx", ".jsx", ".vue", ".svelte", ".component.ts")
# Tests, stories, and mocks exercise the prototype; they are not part of it.
_TEST_FILE = re.compile(
    r"(?:^|/)(?:__tests__|__mocks__|__snapshots__)/|^(?:tests?|cypress|e2e|playwright)/|\.(?:test|spec|stories|story)\.[^/]+$"
)
# Entry points and framework special files wrap screens; they are not components.
_NOT_COMPONENT = re.compile(
    r"(?:^|/)main\.[jt]sx$"
    r"|^(?:src/)?pages/_(?:app|document|error)\.[jt]sx?$"
    r"|^src/routes/(?:.*/)?\+(?:layout|error)\.svelte$"
    r"|^(?:src/)?app/(?:.*/)?(?:layout|loading|error|global-error|not-found|template|default)\.[jt]sx?$"
)
_EXPORTED_TYPE = re.compile(
    r"^\s*export\s+(?:declare\s+)?(?:interface|type|enum)\s+([A-Za-z_$][\w$]*)"
)
# JSON that configures tooling rather than holding prototype data: anything in a
# dot-directory or named like a dotfile, plus the usual config names.
_CONFIG_JSON = re.compile(
    r"^(?:\..*|(?:package(?:-lock)?|npm-shrinkwrap|tsconfig.*|jsconfig.*|angular|"
    r"components|vercel|nx|project|turbo|lerna|firebase|renovate|biome|deno|"
    r"composer|ngsw-config|wrangler|workspace|manifest|.+\.config|.+-config)\.json)$"
)


def _is_tooling_json(path: str) -> bool:
    *directories, name = path.split("/")
    return bool(
        _CONFIG_JSON.match(name)
        or any(d.startswith(".") or d == "node_modules" for d in directories)
    )


@dataclass(frozen=True)
class ChangedFile:
    path: str
    added: int
    deleted: int
    is_new: bool = True  # the prototype created the file; False when it edited one


class InventoryReader(detectors.Reader, Protocol):
    """A `Reader` that can also say which lines the prototype added or removed."""

    def added_lines(self, base: str, path: str) -> list[str]: ...

    def removed_lines(self, base: str, path: str) -> list[str]: ...


@dataclass(frozen=True)
class Component:
    """A changed UI file that is not a screen, and the routes that reach it."""

    name: str
    file: str
    used_by: list[str]


@dataclass(frozen=True)
class Entity:
    """A fixture or exported type the prototype added, and the routes that use
    it. An entity no route uses is isolated."""

    name: str
    kind: str  # "fixture" or "type"
    file: str
    used_by: list[str]
    isolated: bool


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
    components: list[Component] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    clusters: list[list[str]] = field(default_factory=list)
    unclassified: list[str] = field(default_factory=list)
    scope: dict[str, object] = field(default_factory=dict)

    @property
    def counts(self) -> dict[str, int]:
        """The size of each list, read from the lists themselves."""
        return {
            "routes": len(self.routes),
            "screens": len(self.screens),
            "flows": len(self.flows),
            "components": len(self.components),
            "entities": len(self.entities),
            "isolated_entities": sum(1 for e in self.entities if e.isolated),
            "clusters": len(self.clusters),
        }

    def to_dict(self) -> dict[str, object]:
        fields = asdict(self)
        scope = fields.pop("scope")
        return {**fields, "counts": self.counts, "scope": scope}


def scope_check(report: Mapping[str, Any]) -> dict[str, object]:
    """Whether the prototype is over scope. Pure over a report's `stack` and `counts`.

    Without a recognised stack the counts mean nothing, so the check reports
    itself unavailable and never over scope.
    """
    counts = report["counts"]
    limits = dict(THRESHOLDS)
    available = bool(report["stack"])
    reasons = sorted(k for k, limit in limits.items() if counts[k] > limit)
    return {
        "available": available,
        "over_scope": available and bool(reasons),
        "reasons": reasons if available else [],
        "thresholds": limits,
    }


def _is_dynamic(segment: str) -> bool:
    return segment.startswith(":") or (
        segment.startswith("[") and segment.endswith("]")
    )


def _catch_all(segment: str) -> tuple[int, int | None] | None:
    """(fewest, most) segments a variable-length segment takes, or None.

    `[...x]` takes one or more (Next), `[[...x]]` zero or more, and an optional
    SvelteKit parameter `[[x]]` zero or one; `most` is None when unbounded.
    """
    if segment.startswith("[[...") and segment.endswith("]]"):
        return (0, None)
    if segment.startswith("[[") and segment.endswith("]]"):
        return (0, 1)
    if segment.startswith("[...") and segment.endswith("]"):
        return (1, None)
    return None


_Cost = tuple[int, int]  # (catch-alls used, dynamic segments used)


def _match_cost(parts: list[str], segments: list[str]) -> _Cost | None:
    """(catch-alls used, dynamic segments used) when `parts` match `segments`.

    Bottom-up over (part, segment) positions, so time is linear in route length
    times target length and no recursion limit applies.
    """
    width = len(segments)
    # after[j]: the cost of matching the parts already handled to segments[j:].
    after: list[_Cost | None] = [None] * width + [(0, 0)]
    for head in reversed(parts):
        span = _catch_all(head)
        if span is not None and span[1] is None:
            after = _unbounded_row(after, span[0])
        elif span is not None:
            after = _bounded_row(after, span[0], span[1])
        else:
            after = _segment_row(after, head, segments)
    return after[0]


def _unbounded_row(after: list[_Cost | None], least: int) -> list[_Cost | None]:
    """Costs for a catch-all that takes `least` or more segments."""
    width = len(after) - 1
    here: list[_Cost | None] = [None] * (width + 1)
    best: _Cost | None = None  # cheapest after[k] for k >= j + least
    for j in range(width, -1, -1):
        k = j + least
        if k <= width and after[k] is not None:
            best = after[k] if best is None else min(best, after[k])
        here[j] = None if best is None else (best[0] + 1, best[1])
    return here


def _bounded_row(
    after: list[_Cost | None], least: int, most: int
) -> list[_Cost | None]:
    """Costs for an optional part that takes `least` to `most` segments."""
    width = len(after) - 1
    here: list[_Cost | None] = [None] * (width + 1)
    for j in range(width + 1):
        window = [
            c for k in range(j + least, min(j + most, width) + 1) if (c := after[k])
        ]
        if window:
            catch_alls, dynamics = min(window)
            here[j] = (catch_alls + 1, dynamics)
    return here


def _segment_row(
    after: list[_Cost | None], head: str, segments: list[str]
) -> list[_Cost | None]:
    """Costs for one static or dynamic part, which takes exactly one segment."""
    here: list[_Cost | None] = [None] * len(after)
    dynamic = _is_dynamic(head)
    for j, segment in enumerate(segments):
        rest = after[j + 1]
        if rest is not None and (dynamic or head == segment):
            here[j] = (rest[0], rest[1] + dynamic)
    return here


def match_route(target: str, route_paths: Iterable[str]) -> str | None:
    """The route a link target reaches, or None.

    The query string and fragment are dropped. A static route beats a dynamic
    one, a dynamic one beats a catch-all (`[...slug]`, `[[...slug]]`), and a
    `${...}` placeholder in the target matches a dynamic segment.
    """
    segments = [s for s in re.split(r"[?#]", target, maxsplit=1)[0].split("/") if s]
    best: tuple[tuple[int, int], str] | None = None
    for route in route_paths:
        cost = _match_cost([p for p in route.split("/") if p], segments)
        if cost is not None and (best is None or cost < best[0]):
            best = (cost, route)
    return best[1] if best else None


def _closure(
    start: str, imports: Mapping[str, set[str]], stop: set[str] = frozenset()
) -> set[str]:
    """`start` and every file it reaches through imports, not entering `stop`.

    `stop` holds the route-defining files and the screens: a screen that imports
    the router (or another screen) does not own what those files reach.
    """
    seen = {start}
    pending = [start]
    while pending:
        for nxt in imports.get(pending.pop(), ()):
            if nxt not in seen and nxt not in stop:
                seen.add(nxt)
                pending.append(nxt)
    return seen


def _clusters(
    screens: Iterable[str], flows: Iterable[tuple[str, str]]
) -> list[list[str]]:
    """Screens grouped by the flows between them (union-find, links undirected)."""
    parent = {s: s for s in screens}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for a, b in flows:
        parent[find(a)] = find(b)
    groups: dict[str, list[str]] = {}
    for screen in sorted(parent):
        groups.setdefault(find(screen), []).append(screen)
    return sorted(groups.values())


class _Candidate(NamedTuple):
    """An entity before the routes that use it are known."""

    name: str
    kind: str  # "type" or "fixture"
    file: str  # where it is declared
    users: set[str]  # the files that use it


@dataclass
class _ImportGraph:
    """The changed source files and how they import each other.

    `imports` holds every file a source imports (changed or not); `closures`
    holds the changed files each source reaches. A file `user` reaches
    `target` when a file in its closure imports `target`, so a re-export
    (barrel) does not hide a use.
    """

    sources: Mapping[str, str]
    imports: Mapping[str, set[str]]
    closures: Mapping[str, set[str]]
    _users: dict[str, set[str]] | None = None
    _identifiers: dict[str, Counter[str]] = field(default_factory=dict)

    def users_of(self, target: str) -> set[str]:
        """The sources that reach `target`. One reverse index per report, so a
        prototype with many type files does not walk each closure per type."""
        if self._users is None:
            self._users = {}
            for user, closure in self.closures.items():
                for reached in set().union(*(self.imports[c] for c in closure)):
                    self._users.setdefault(reached, set()).add(user)
        return self._users.get(target, set())

    def identifiers(self, path: str) -> Counter[str]:
        """How often each identifier-like word occurs in `path`, counted once."""
        if path not in self._identifiers:
            self._identifiers[path] = Counter(
                _IDENTIFIER.findall(self.sources.get(path, ""))
            )
        return self._identifiers[path]


def _entities(
    base: str,
    paths: list[str],
    new_files: set[str],
    graph: _ImportGraph,
    ui_files: set[str],
    reader: InventoryReader,
) -> list[_Candidate]:
    """(name, kind, file, user files) for each entity the prototype added."""
    found: list[_Candidate] = []
    for path in paths:
        if path.endswith(".json"):
            found.extend(_fixture_entity(path, new_files, graph))
        elif path.endswith(_TYPE_SUFFIXES) and not _TEST_FILE.search(path):
            found.extend(_type_entities(base, path, graph, ui_files, reader))
    return found


def _fixture_entity(
    path: str, new_files: set[str], graph: _ImportGraph
) -> list[_Candidate]:
    """The fixture a new JSON data file is, if it is one."""
    if path not in new_files or _is_tooling_json(path) or _TEST_FILE.search(path):
        return []
    name = posixpath.basename(path)
    users = graph.users_of(path) | {f for f, t in graph.sources.items() if name in t}
    return [_Candidate(name[: -len(".json")], "fixture", path, users)]


def _type_entities(
    base: str,
    path: str,
    graph: _ImportGraph,
    ui_files: set[str],
    reader: InventoryReader,
) -> list[_Candidate]:
    """Each exported type the prototype declared in `path`: added, not an
    edit of an existing type, and not inside a comment. A file that declares
    no exported type is not diffed."""
    declared_now = _exported_types(_lines(reader.read(path) or ""))
    if not declared_now:
        return []
    edited = _exported_types(reader.removed_lines(base, path))
    added = _exported_types(reader.added_lines(base, path))
    names = sorted((added - edited) & declared_now)
    if not names:
        return []
    users = [f for f in graph.users_of(path) if f != path and not _TEST_FILE.search(f)]
    own_identifiers = graph.identifiers(path) if path in ui_files else Counter()
    found = []
    for name in names:
        using = {f for f in users if name in graph.identifiers(f)}
        if own_identifiers[name] > 1:
            using.add(path)  # a screen or component that uses its own type
        found.append(_Candidate(name, "type", path, using))
    return found


_IDENTIFIER = re.compile(r"[\w$]+")


def _exported_types(lines: Iterable[str]) -> set[str]:
    """The exported type names declared at the start of a line. A lone `\r`
    ends a line in a source file, though not in a diff."""
    return {
        m.group(1)
        for line in lines
        for part in line.split("\r")
        if (m := _EXPORTED_TYPE.match(part))
    }


#: The longest file the inventory reads, in characters. A longer one (a
#: bundle, generated data) is treated as unreadable and never lexed.
MAX_SOURCE_CHARS = 1_000_000


def _lines(text: str) -> list[str]:
    """`text` split at newlines only. str.splitlines also splits at form
    feeds, U+2028, and other characters git keeps inside one line."""
    return text.removesuffix("\n").split("\n") if text else []


class _CommentStrippingReader:
    """`reader` with comments removed from source files, so commented-out code
    declares no route, link, import, type, or use. Each file is read and lexed
    once per report; one over `MAX_SOURCE_CHARS` reads as None."""

    def __init__(self, reader: InventoryReader) -> None:
        self._reader = reader
        self._texts: dict[str, str | None] = {}

    def read(self, path: str) -> str | None:
        if path not in self._texts:
            self._texts[path] = self._read(path)
        return self._texts[path]

    def _read(self, path: str) -> str | None:
        text = self._reader.read(path)
        if text is None or len(text) > MAX_SOURCE_CHARS:
            return None
        if not path.endswith(_SOURCE_SUFFIXES):
            return text
        return detectors.strip_comments(text)

    def exists(self, path: str) -> bool:
        return self._reader.exists(path)

    def added_lines(self, base: str, path: str) -> list[str]:
        return self._reader.added_lines(base, path)

    def removed_lines(self, base: str, path: str) -> list[str]:
        return self._reader.removed_lines(base, path)


def build_report(
    base: str,
    changed: list[ChangedFile],
    reader: InventoryReader,
    *,
    label: str | None = None,
) -> Report:
    """Summarise `changed` against the commit `base`; the report names the base
    `label` when given. Pure: every file read goes through `reader`."""
    reader = _CommentStrippingReader(reader)
    added = sum(c.added for c in changed)
    deleted = sum(c.deleted for c in changed)
    paths = sorted(c.path for c in changed)
    report = Report(
        base=base if label is None else label,
        files_changed=len(changed),
        loc_added=added,
        loc_deleted=deleted,
        loc_delta=added - deleted,
        unclassified=paths,
    )

    # A deleted file is not part of the prototype; it stays unclassified.
    existing_paths = [p for p in paths if reader.exists(p)]
    detections = detectors.detect_frameworks(existing_paths, reader)
    if detections:
        _add_stack_findings(report, base, changed, existing_paths, detections, reader)
    report.scope = scope_check(report.to_dict())
    return report


def _add_stack_findings(
    report: Report,
    base: str,
    changed: list[ChangedFile],
    paths: list[str],  # the changed files that still exist at HEAD
    detections: list[tuple[detectors.Framework, list[Route]]],
    reader: InventoryReader,
) -> None:
    """Fill `report`'s routes, screens, flows, components, entities, and
    clusters from what the detected frameworks declare."""
    routes = _merged_routes(detections)
    ordered = [routes[p] for p in sorted(routes)]
    screen_files = {r.file for r in ordered if r.file}
    routing_files = screen_files | {r.defined_in for r in ordered}

    source_paths = {p for p in paths if p.endswith(_SOURCE_SUFFIXES)} | screen_files
    sources = {p: reader.read(p) or "" for p in sorted(source_paths)}
    all_imports = {
        p: detectors.imported_files(p, t, reader) for p, t in sources.items()
    }
    changed_imports = {p: i & sources.keys() for p, i in all_imports.items()}
    frameworks = [fw for fw, _ in detections]
    links = {p: detectors.extract_links(frameworks, t) for p, t in sources.items()}

    # A screen or router file does not own what another such file reaches.
    closures = {p: _closure(p, changed_imports, routing_files - {p}) for p in sources}
    graph = _ImportGraph(sources, all_imports, closures)
    reach = {r.path: closures[r.file] for r in ordered if r.file}
    flows = _flows(reach, links, routes)
    components = _components(paths, routing_files, reach)
    component_files = {c.file for c in components}
    entities = _entity_records(
        _entities(
            base,
            paths,
            {c.path for c in changed if c.is_new},
            graph,
            screen_files | component_files,
            reader,
        ),
        component_files,
        reach,
    )

    classified = routing_files | component_files | {e.file for e in entities}
    report.stack = [fw.name for fw in frameworks]
    report.routes = [
        {"path": r.path, "file": r.file, "defined_in": r.defined_in} for r in ordered
    ]
    report.screens = [{"route": r.path, "file": r.file} for r in ordered]
    report.flows = [{"from": a, "to": b} for a, b in sorted(flows)]
    report.components = components
    report.entities = entities
    report.clusters = _clusters(routes, flows)
    report.unclassified = sorted(set(report.unclassified) - classified)


def _merged_routes(
    detections: list[tuple[detectors.Framework, list[Route]]],
) -> dict[str, Route]:
    """Every detected route by path; the first framework to declare a path wins."""
    routes: dict[str, Route] = {}
    for _, found in detections:
        for route in found:
            routes.setdefault(route.path, route)
    return routes


def _flows(
    reach: Mapping[str, set[str]],
    links: Mapping[str, list[str]],
    routes: Mapping[str, Route],
) -> set[tuple[str, str]]:
    """(from route, to route) for each link a screen's files make to another
    route. Each distinct target is matched once, however many screens reach it."""
    destinations: dict[str, str | None] = {}
    flows = set()
    for route, files in reach.items():
        for path in files:
            for target in links[path]:
                if target not in destinations:
                    destinations[target] = match_route(target, routes)
                destination = destinations[target]
                if destination and destination != route:
                    flows.add((route, destination))
    return flows


def _components(
    paths: list[str], routing_files: set[str], reach: Mapping[str, set[str]]
) -> list[Component]:
    """Each changed UI file that is neither a screen, a router, a test, nor a
    framework special file, with the routes that reach it; sorted by file."""
    return [
        Component(
            name=posixpath.basename(p).split(".")[0],
            file=p,
            used_by=sorted(r for r, files in reach.items() if p in files),
        )
        for p in sorted(paths)
        if p.endswith(_COMPONENT_SUFFIXES)
        and not _TEST_FILE.search(p)
        and not _NOT_COMPONENT.search(p)
        and p not in routing_files
    ]


def _entity_records(
    found: list[_Candidate],
    component_files: set[str],
    reach: Mapping[str, set[str]],
) -> list[Entity]:
    """The report's entity entries, sorted by name and file. A type only its
    own component uses (like `ButtonProps`) is no entity."""
    records = []
    for entity in found:
        if (
            entity.kind == "type"
            and entity.file in component_files
            and entity.users <= {entity.file}
        ):
            continue
        used_by = sorted(r for r, files in reach.items() if files & entity.users)
        records.append(
            Entity(entity.name, entity.kind, entity.file, used_by, not used_by)
        )
    return sorted(records, key=lambda e: (e.name, e.file))


# Plain text diffs whatever the user's config or attributes say: no external diff
# tool, no textconv filter, no "Binary files differ" for a `-diff` or `binary` path,
# and paths from the repository root even under `diff.relative`.
_DIFF_FLAGS = (
    "--no-ext-diff",
    "--no-textconv",
    "--text",
    "--no-color",
    "--no-relative",
)


def _nul_fields(output: str) -> list[str]:
    """The fields of `-z` output, without the empty one after the last NUL."""
    return [part for part in output.split("\0") if part]


#: The largest blob the reader fetches, in bytes. UTF-8 takes at most four bytes
#: a character, so a larger blob is over `MAX_SOURCE_CHARS` without reading it.
MAX_BLOB_BYTES = 4 * MAX_SOURCE_CHARS
#: Pathspecs per batched `git diff`, well under any argument-length limit.
_DIFF_BATCH = 500
# A path git would C-quote in diff headers even with core.quotepath off; such a
# path is diffed on its own instead of being parsed out of a batch.
_QUOTED_BY_GIT = re.compile(r'[\x00-\x1f\x7f"\\]')


class GitError(Exception):
    """A git command failed; the message is git's own stderr."""


class GitReader:
    """`InventoryReader` over a git repository, plus the git calls the CLI needs.

    Blobs of the changed sources are read by object id in one
    `git cat-file --batch` call and their diffs in a few batched `git diff`
    calls, so the git work does not grow by a process per file. A blob over
    `MAX_BLOB_BYTES` is never read, and a diff with either side over it never
    runs.
    """

    def __init__(self, repo: str) -> None:
        self._repo = repo
        self._head: dict[str, _Blob] | None = None
        self._merge_base: dict[str, _Blob] | None = None
        self._changed: list[str] = []
        self._texts: dict[str, str | None] = {}  # blob id -> text
        self._diffs: dict[str, tuple[list[str], list[str]]] = {}
        self._fetched = False

    def _run(self, args: Iterable[str], stdin: bytes | None = None) -> bytes:
        try:
            result = subprocess.run(
                ["git", "-C", self._repo, "-c", "core.quotepath=off", *args],
                input=stdin,
                capture_output=True,
                check=False,
            )
        except OSError as exc:
            raise GitError(str(exc)) from exc
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", "replace").strip()
            raise GitError(message or f"git {next(iter(args), '')} failed")
        return result.stdout

    def _git(self, *args: str) -> str:
        # Decoded by hand: text mode would turn a lone "\r" into a line break.
        return self._run(args).decode("utf-8", "replace")

    def _git_paths(self, *args: str) -> str:
        # Paths round-trip to git unchanged: a byte that is not UTF-8 becomes a
        # surrogate, which subprocess encodes back to the same byte.
        return self._run(args).decode("utf-8", "surrogateescape")

    def default_base(self) -> tuple[str, str]:
        """The default branch as `(full ref, short name)`: what `origin/HEAD`
        names, else `origin/main`, `origin/master`, local `main`, then local
        `master`. Git gets the full ref, so a tag
        `main` or a local branch `origin/main` cannot stand in for it."""
        self._git("rev-parse", "--git-dir")  # surfaces git's own "not a repository"
        try:
            head = self._git(
                "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"
            ).strip()
        except GitError:
            head = ""
        candidates = [head] if head.startswith("refs/remotes/") else []
        candidates += [
            "refs/remotes/origin/main",
            "refs/remotes/origin/master",
            "refs/heads/main",
            "refs/heads/master",
        ]
        for ref in candidates:
            try:
                self._git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
            except GitError:
                continue
            return ref, ref.removeprefix("refs/heads/").removeprefix("refs/remotes/")
        raise GitError(
            "no default branch: origin/HEAD, origin/main, origin/master, main, and"
            " master all fail to resolve"
        )

    def verify_base(self, base: str) -> str:
        """The commit `base` names, as a full hash, or `GitError`. Callers pass
        the hash to git, never `base`, so a ref named like an option (a tag
        `--output=x`) cannot be read as one."""
        try:
            return self._git(
                "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}"
            ).strip()
        except GitError as exc:
            raise GitError(f"invalid base ref {base!r}: {exc}") from exc

    def changed(self, base: str) -> list[ChangedFile]:
        span = f"{base}...HEAD"
        numstat = self._git_paths(
            "diff",
            *_DIFF_FLAGS,
            "--numstat",
            "--no-renames",
            "-z",
            "--end-of-options",
            span,
        )
        created = set(
            _nul_fields(
                self._git_paths(
                    "diff",
                    *_DIFF_FLAGS,
                    "--name-only",
                    "--diff-filter=A",
                    "--no-renames",
                    "-z",
                    "--end-of-options",
                    span,
                )
            )
        )
        changed = []
        for record in _nul_fields(numstat):
            added, deleted, path = record.split("\t", 2)
            # Binary files report "-" for both counts.
            changed.append(
                ChangedFile(
                    path,
                    int(added) if added.isdigit() else 0,
                    int(deleted) if deleted.isdigit() else 0,
                    path in created,
                )
            )
        self._changed = [c.path for c in changed]
        return changed

    def _diff(self, base: str, paths: list[str]) -> str:
        return self._git(
            "diff",
            *_DIFF_FLAGS,
            "-U0",
            "--no-renames",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            "--end-of-options",
            f"{base}...HEAD",
            "--",
            *(f":(top,literal){p}" for p in paths),
        )

    def _diff_lines(self, base: str, path: str) -> tuple[list[str], list[str]]:
        if path in self._diffs:
            return self._diffs[path]
        if not (self._fits(path) and self._fits_merge_base(base, path)):
            self._diffs[path] = ([], [])  # a side over the bound is never diffed
            return self._diffs[path]
        batch = [
            p
            for p in self._changed
            if p.endswith(_TYPE_SUFFIXES)
            and _batchable(p)
            and p not in self._diffs
            and self._fits(p)
            and self._fits_merge_base(base, p)
        ]
        if path not in batch:  # a path git quotes: diffed on its own
            self._diffs[path] = _hunk_lines(_lines(self._diff(base, [path])))
            return self._diffs[path]
        for start in range(0, len(batch), _DIFF_BATCH):
            chunk = batch[start : start + _DIFF_BATCH]
            by_file = _diff_lines_by_file(self._diff(base, chunk))
            for p in chunk:
                self._diffs[p] = by_file.get(p, ([], []))
        return self._diffs[path]

    def added_lines(self, base: str, path: str) -> list[str]:
        return self._diff_lines(base, path)[0]

    def removed_lines(self, base: str, path: str) -> list[str]:
        return self._diff_lines(base, path)[1]

    def _tree(self, commit: str) -> dict[str, _Blob]:
        listing = self._git_paths("ls-tree", "-r", "-l", "--full-tree", "-z", commit)
        tree = {}
        for record in _nul_fields(listing):
            meta, path = record.split("\t", 1)
            _mode, kind, oid, size = meta.split()
            if kind == "blob" and size.isdigit():
                tree[path] = _Blob(oid, int(size))
        return tree

    def _head_tree(self) -> dict[str, _Blob]:
        if self._head is None:
            self._head = self._tree("HEAD")
        return self._head

    def _fits(self, path: str) -> bool:
        blob = self._head_tree().get(path)
        return blob is not None and blob.size <= MAX_BLOB_BYTES

    def _fits_merge_base(self, base: str, path: str) -> bool:
        """Whether the base side of `path`'s diff is absent or within the bound."""
        if self._merge_base is None:
            commit = self._git("merge-base", "--end-of-options", base, "HEAD").strip()
            self._merge_base = self._tree(commit)
        blob = self._merge_base.get(path)
        return blob is None or blob.size <= MAX_BLOB_BYTES

    def exists(self, path: str) -> bool:
        return path in self._head_tree()

    def _fetch(self, oids: list[str]) -> None:
        """Read the blobs `oids` names in one `git cat-file --batch`. Each input
        line is an object id, so no path can name another object."""
        out = self._run(
            ["cat-file", "--batch"], "".join(f"{o}\n" for o in oids).encode()
        )
        pos = 0
        for oid in oids:
            end = out.find(b"\n", pos)
            header = out[pos:end].split() if end >= 0 else []
            if len(header) != 3 or not header[2].isdigit():
                return  # short or odd output: the rest are read one by one
            pos = end + 1
            size = int(header[2])
            if header[1] == b"blob" and size <= MAX_BLOB_BYTES:
                self._texts[oid] = out[pos : pos + size].decode("utf-8", "replace")
            pos += size + 1  # the content, then its newline

    def read(self, path: str) -> str | None:
        if not self._fits(path):
            return None
        oid = self._head_tree()[path].oid
        if oid not in self._texts and not self._fetched:
            # The changed sources are read together, each distinct blob once.
            self._fetched = True
            sources = [p for p in self._changed if p.endswith(_SOURCE_SUFFIXES)]
            wanted = {self._head_tree()[p].oid for p in sources if self._fits(p)}
            self._fetch(sorted(wanted | {oid}))
        if oid not in self._texts:
            try:
                self._texts[oid] = self._git("cat-file", "blob", oid)
            except GitError:
                self._texts[oid] = None
        return self._texts[oid]


class _Blob(NamedTuple):
    oid: str
    size: int


def _batchable(path: str) -> bool:
    """Whether git writes `path` in a diff header as it is: nothing git quotes,
    and no byte that is not UTF-8, so the header decodes to the same string."""
    return not _QUOTED_BY_GIT.search(path) and not any(
        "\udc80" <= c <= "\udcff" for c in path
    )


def _hunk_lines(lines: Iterable[str]) -> tuple[list[str], list[str]]:
    """(added, removed) lines of one file's `-U0` diff, header lines skipped."""
    in_hunk = False
    added: list[str] = []
    removed: list[str] = []
    for line in lines:
        if line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("+"):
            added.append(line[1:])
        elif in_hunk and line.startswith("-"):
            removed.append(line[1:])
    return added, removed


def _diff_lines_by_file(diff: str) -> dict[str, tuple[list[str], list[str]]]:
    """(added, removed) lines per file of a multi-file `-U0` diff. A file's
    section starts at `diff --git`; its name is on the `+++ b/` line, which no
    hunk line can be, since every hunk line starts with `+`, `-`, or `\\`
    after the `@@` line."""
    sections: dict[str, list[str]] = {}
    current: list[str] = []
    in_header = False
    for line in _lines(diff):
        if line.startswith("diff --git "):
            current, in_header = [], True
        elif in_header and line.startswith("+++ b/"):
            # Git ends the line with a tab when the path holds a space.
            sections[line[len("+++ b/") :].removesuffix("\t")] = current
        elif line.startswith("@@"):
            in_header = False
            current.append(line)
        elif not in_header:
            current.append(line)
    return {path: _hunk_lines(lines) for path, lines in sections.items()}


def main(argv: list[str] | None = None, *, platform: str | None = None) -> int:
    if (platform or sys.platform).startswith("win"):
        print("web_prototype_inventory: Windows is not supported yet", file=sys.stderr)
        return EXIT_ERROR
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--repo", default=".", help="repository to inspect (default: .)"
    )
    parser.add_argument(
        "--base",
        help=(
            "base ref (default: origin/HEAD, else origin/main, origin/master,"
            " local main, then local master)"
        ),
    )
    parser.add_argument(
        "--scope",
        action="store_true",
        help="print only the stack, the counts, and the scope check",
    )
    args = parser.parse_args(argv)

    reader = GitReader(args.repo)
    try:
        base_ref, base_name = (
            reader.default_base() if args.base is None else (args.base, args.base)
        )
        base_commit = reader.verify_base(base_ref)
        report = build_report(
            base_commit, reader.changed(base_commit), reader, label=base_name
        ).to_dict()
    except GitError as exc:
        print(f"web_prototype_inventory: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if args.scope:
        report = {key: report[key] for key in ("stack", "counts", "scope")}
    print(json.dumps(report, indent=2))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
