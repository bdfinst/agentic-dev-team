"""web_prototype_detectors.py — route and link detection per web framework.

Heuristic regex parsing for `web_prototype_inventory.py`, stdlib only (ADR
0014/0015). One pure function per framework turns the changed files of a
prototype into routes; a per-framework table lists the link forms to look for.
Everything reads through a `Reader`, so the functions run on any file source.

Known limits, by design: a framework is recognised from the files the
prototype changed (plus a root `package.json` for Next), and only absolute link
targets are followed. React Router nesting is resolved (JSX `<Route>` children
and `children:` arrays): a route that has children is a layout, not a screen,
and child paths are joined to their parent's. Vue and Angular route lists are
read flat: `children` routes are not joined into paths, and a layout route that
names a component still counts as a screen. Next parallel slots (`@slot`) and
intercepting routes (`(.)x`, `(..)x`, `(...)x`) yield no route. `strip_comments`
treats a quote that never closes (an apostrophe in markup text) as a string to
the end of the file, so comments after it stay in, and it reads `//` in markup
text (a bare URL) as a comment start.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol


class Reader(Protocol):
    """Read access to the prototype's files at HEAD."""

    def read(self, path: str) -> str | None: ...

    def exists(self, path: str) -> bool: ...


@dataclass(frozen=True)
class Route:
    path: str  # as written, with a leading "/" (dynamic segments kept)
    file: str | None  # the screen file; None when the component is not found
    defined_in: str  # the file that declares the route


@dataclass(frozen=True)
class Framework:
    name: str
    detect: Callable[[Sequence[str], Reader], list[Route]]
    link_tags: str  # regex alternation of the tag names that navigate
    link_attrs: tuple[re.Pattern[str], ...]  # run on a link tag's attributes
    link_calls: tuple[re.Pattern[str], ...]  # run on the whole file


# -- shared parsing ---------------------------------------------------------

_SCRIPT_EXTS = (".tsx", ".jsx", ".ts", ".js")
_RESOLVE_EXTS = (".tsx", ".ts", ".jsx", ".js", ".vue", ".svelte", ".json", ".mjs")
# A quoted string; the group is its content.
_S = r"""["'`]([^"'`]+)["'`]"""

_IMPORT_FROM = re.compile(
    r"""\bimport\s+(?:type\s+)?(?:(\w+)\s*,?\s*)?(?:\{([^}]*)\}\s*)?from\s*["']([^"']+)["']"""
)
_IMPORT_ANY = re.compile(
    r"""\b(?:from|import|require)\s*\(?\s*["']([^"']+)["']|\btemplateUrl\s*:\s*["']([^"']+)["']"""
)


def as_route_path(raw: str) -> str:
    """`login` and `/login/` both become `/login`; the empty path is `/`."""
    path = "/" + raw.strip().strip("/")
    return path


def resolve_import(from_file: str, spec: str, reader: Reader) -> str | None:
    """The repository path a relative (or `@/`) import points at, or None."""
    if spec.startswith("@/"):
        base = "src/" + spec[2:]
    elif spec.startswith("."):
        base = posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec))
    else:
        return None
    candidates = [base]
    candidates += [base + ext for ext in _RESOLVE_EXTS]
    candidates += [f"{base}/index{ext}" for ext in _RESOLVE_EXTS]
    return next((c for c in candidates if reader.exists(c)), None)


def imported_files(path: str, text: str, reader: Reader) -> set[str]:
    """Every repository file `text` (the content of `path`) imports or loads."""
    specs = {m.group(1) or m.group(2) for m in _IMPORT_ANY.finditer(text)}
    resolved = {resolve_import(path, s, reader) for s in specs}
    return {r for r in resolved if r and r != path}


def _imports_by_name(text: str) -> dict[str, str]:
    """Bound name -> module specifier, for default and named imports."""
    names: dict[str, str] = {}
    for default, named, spec in _IMPORT_FROM.findall(text):
        if default:
            names[default] = spec
        for part in filter(None, (n.strip() for n in named.split(","))):
            names[part.split(" as ")[-1].strip()] = spec
    return names


# Longer than any real tag's attributes; bounds the scan of a tag that never closes.
_MAX_TAG_CHARS = 10_000


def _attrs_at(text: str, start: int) -> str:
    """The attribute text of the tag whose name ends at `start`, braces and quotes aware.

    A `<` outside braces and quotes starts the next tag, so it ends this one too.
    """
    i = start
    end = min(len(text), start + _MAX_TAG_CHARS)
    depth, quote = 0, ""
    while i < end:
        ch = text[i]
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'`":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch in "<>" and depth <= 0:
            break
        i += 1
    return text[start:i]


def _tag_attrs(text: str, names: str) -> Iterator[str]:
    """The attribute text of each `<name ...>` tag."""
    for match in re.finditer(rf"<(?:{names})\b", text):
        yield _attrs_at(text, match.end())


def _screen_file(
    defined_in: str, name: str | None, spec: str | None, reader: Reader
) -> str | None:
    """Resolve a route's component, named (through the file's imports) or imported inline."""
    if name:
        spec = _imports_by_name(reader.read(defined_in) or "").get(name)
    return resolve_import(defined_in, spec, reader) if spec else None


def _read_scripts(
    changed: Sequence[str], reader: Reader, marker: str
) -> Iterator[tuple[str, str]]:
    """The changed script files whose text contains `marker`."""
    for path in changed:
        if path.endswith(_SCRIPT_EXTS):
            text = reader.read(path) or ""
            if marker in text:
                yield path, text


# -- route detectors ---------------------------------------------------------

_JSX_PATH = re.compile(r"""\bpath\s*=\s*["']([^"']*)["']""")
_JSX_COMPONENT = re.compile(
    r"""(?:\belement\s*=\s*\{\s*<\s*|\bComponent\s*=\s*\{\s*)([A-Z]\w*)"""
)
_ROUTE_TAG = re.compile(r"<Route\b|</Route\s*>")
_RR_PATH = re.compile(r"""\bpath\s*:\s*["']([^"']*)["']""")
_RR_INDEX = re.compile(r"\bindex\s*:\s*true\b")
_RR_COMPONENT = re.compile(r"""(?:\belement\s*:\s*<\s*|\bComponent\s*:\s*)([A-Z]\w*)""")
_RR_CHILDREN = re.compile(r"\bchildren\s*:")


@dataclass
class _RouteNode:
    """One React Router route as written, before nesting is resolved."""

    raw: str | None  # the `path` as written; None for an index or pathless route
    index: bool
    component: str | None
    parent: int | None  # the enclosing route's position in the node list
    has_children: bool = False


def _join_path(parent: str, raw: str) -> str:
    return as_route_path(raw if raw.startswith("/") else f"{parent}/{raw}")


def _jsx_route_nodes(text: str) -> list[_RouteNode]:
    nodes: list[_RouteNode] = []
    open_tags: list[int] = []
    for tag in _ROUTE_TAG.finditer(text):
        if tag.group().startswith("</"):
            if open_tags:
                open_tags.pop()
            continue
        attrs = _attrs_at(text, tag.end())
        found = _JSX_PATH.search(attrs)
        component = _JSX_COMPONENT.search(attrs)
        parent = open_tags[-1] if open_tags else None
        if parent is not None:
            nodes[parent].has_children = True
        nodes.append(
            _RouteNode(
                found.group(1) if found else None,
                bool(re.search(r"\bindex\b", attrs)),
                component.group(1) if component else None,
                parent,
            )
        )
        if not attrs.rstrip().endswith("/"):
            open_tags.append(len(nodes) - 1)
    return nodes


def _skip_literal(text: str, start: int) -> int:
    """The position after the string or comment that starts at `start`, or `start`."""
    if text.startswith("//", start):
        end = text.find("\n", start)
        return len(text) if end < 0 else end
    if text.startswith("/*", start):
        end = text.find("*/", start + 2)
        return len(text) if end < 0 else end + 2
    quote = text[start]
    if quote not in "\"'`":
        return start
    i = start + 1
    while i < len(text) and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return i + 1


_HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _blank(comment: str) -> str:
    """A comment's replacement: its line breaks only, so line numbers hold."""
    return "\n" * comment.count("\n") or " "


def strip_comments(text: str) -> str:
    """`text` without `//`, `/* */`, and `<!-- -->` comments; strings are kept.

    A quote that never closes (an apostrophe in markup text) hides the comments
    after it, which are then kept.
    """
    text = _HTML_COMMENT.sub(lambda m: _blank(m.group()), text)
    kept: list[str] = []
    start = i = 0
    while i < len(text):
        end = _skip_literal(text, i)
        if end == i:
            i += 1
            continue
        if text.startswith(("//", "/*"), i):
            kept += [text[start:i], _blank(text[i:end])]
            start = end
        i = end
    kept.append(text[start:])
    return "".join(kept)


def _brace_blocks(text: str) -> list[tuple[int | None, str]]:
    """Each `{...}` block as (enclosing block, its own text minus nested blocks).

    A brace inside a string or a comment does not count. Strings stay in the
    block's text; comments are dropped. Outer blocks come before inner ones.
    """
    blocks: list[tuple[int | None, list[str]]] = []
    open_blocks: list[int] = []
    i = 0
    while i < len(text):
        skipped = _skip_literal(text, i)
        if skipped != i:
            if open_blocks and not text.startswith(("//", "/*"), i):
                blocks[open_blocks[-1]][1].append(text[i:skipped])
            i = skipped
            continue
        ch = text[i]
        if ch == "{":
            if open_blocks:
                blocks[open_blocks[-1]][1].append(" ")
            blocks.append((open_blocks[-1] if open_blocks else None, []))
            open_blocks.append(len(blocks) - 1)
        elif ch == "}" and open_blocks:
            open_blocks.pop()
        elif open_blocks:
            blocks[open_blocks[-1]][1].append(ch)
        i += 1
    return [(parent, "".join(chunks)) for parent, chunks in blocks]


def _object_route_nodes(text: str) -> list[_RouteNode]:
    blocks = _brace_blocks(text)
    nodes: list[_RouteNode] = []
    node_of: dict[int, int] = {}  # block position -> node position
    for position, (parent, own) in enumerate(blocks):
        found = _RR_PATH.search(own)
        index = bool(_RR_INDEX.search(own))
        if not (found or index):
            continue
        enclosing = parent
        while enclosing is not None and enclosing not in node_of:
            enclosing = blocks[enclosing][0]
        component = _RR_COMPONENT.search(own)
        parent_node = node_of[enclosing] if enclosing is not None else None
        if parent_node is not None:
            nodes[parent_node].has_children = True
        node_of[position] = len(nodes)
        nodes.append(
            _RouteNode(
                found.group(1) if found else None,
                index,
                component.group(1) if component else None,
                parent_node,
                bool(_RR_CHILDREN.search(own)),
            )
        )
    return nodes


def _screens_of(nodes: list[_RouteNode], file: str, reader: Reader) -> list[Route]:
    """A route per leaf that renders a component; a layout route is no screen."""
    paths: list[str] = []
    for node in nodes:
        base = paths[node.parent] if node.parent is not None else "/"
        paths.append(base if node.raw is None else _join_path(base, node.raw))
    return [
        Route(path, _screen_file(file, node.component, None, reader), file)
        for node, path in zip(nodes, paths, strict=True)
        if node.component
        and not node.has_children
        and (node.raw is not None or node.index)
    ]


def detect_react_router(changed: Sequence[str], reader: Reader) -> list[Route]:
    routes = []
    for path, text in _read_scripts(changed, reader, "react-router"):
        for nodes in (_jsx_route_nodes(text), _object_route_nodes(text)):
            routes.extend(_screens_of(nodes, path, reader))
    return routes


_OBJ_COMPONENT = re.compile(
    r"""\bpath\s*:\s*["']([^"']*)["'](?:[^{}]|\{[^{}]*\})*?\b(?:component|loadComponent)\s*:\s*"""
    r"""(?:\(\s*\)\s*=>\s*import\(\s*["']([^"']+)["']\s*\)|([A-Z]\w*))"""
)


def _detect_object_routes(
    changed: Sequence[str], reader: Reader, marker: str
) -> list[Route]:
    routes = []
    for path, text in _read_scripts(changed, reader, marker):
        for raw, spec, name in _OBJ_COMPONENT.findall(text):
            routes.append(
                Route(as_route_path(raw), _screen_file(path, name, spec, reader), path)
            )
    return routes


def detect_vue_router(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _detect_object_routes(changed, reader, "vue-router")


def detect_angular_routes(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _detect_object_routes(changed, reader, "@angular/router")


def _uses_next(reader: Reader) -> bool:
    try:
        manifest = json.loads(reader.read("package.json") or "")
    except (ValueError, RecursionError):
        return False
    if not isinstance(manifest, dict):
        return False
    return any(
        isinstance(deps, dict) and "next" in deps
        for deps in (manifest.get("dependencies"), manifest.get("devDependencies"))
    )


# Next's parallel slots (`@slot`) and intercepting routes (`(.)x`, `(..)x`, `(...)x`)
# render inside or over another route; they are not routes of their own.
_NOT_A_ROUTE_SEGMENT = re.compile(r"@|\(\.{1,3}\)")


def _file_routes(changed: Sequence[str], pattern: re.Pattern[str]) -> list[Route]:
    routes = []
    for path in changed:
        match = pattern.match(path)
        if match:
            raw = [s for s in (match.group(1) or "").split("/") if s]
            if any(_NOT_A_ROUTE_SEGMENT.match(s) for s in raw):
                continue  # a parallel slot or an intercepting route
            segments = [s for s in raw if not (s.startswith("(") and s.endswith(")"))]
            if segments and segments[-1] == "index":
                segments.pop()
            routes.append(Route("/" + "/".join(segments), path, path))
    return routes


_NEXT_APP = re.compile(r"^(?:src/)?app/(?:(.*)/)?page\.(?:tsx|jsx|ts|js)$")
_NEXT_PAGES = re.compile(
    r"^(?:src/)?pages/(?!(?:.*/)?_)(?!api/)(.+)\.(?:tsx|jsx|ts|js)$"
)
_SVELTEKIT = re.compile(r"^src/routes/(?:(.*)/)?\+page\.svelte$")


def detect_next_app(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _file_routes(changed, _NEXT_APP) if _uses_next(reader) else []


def detect_next_pages(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _file_routes(changed, _NEXT_PAGES) if _uses_next(reader) else []


def detect_sveltekit(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _file_routes(changed, _SVELTEKIT)


# -- link forms ----------------------------------------------------------------


def _p(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


_HREF = _p(
    rf"\bhref\s*=\s*\{{?\s*{_S}"
)  # <a href>, Next <Link href>, SvelteKit anchors

FRAMEWORKS = (
    Framework(
        "react-router",
        detect_react_router,
        "Link|NavLink|Navigate",
        (_p(rf"\bto\s*=\s*\{{?\s*{_S}"),),
        (_p(rf"\bnavigate\(\s*{_S}"),),
    ),
    Framework(
        "next-app",
        detect_next_app,
        "Link",
        (),
        (_p(rf"\brouter\.(?:push|replace)\(\s*{_S}"),),
    ),
    Framework(
        "next-pages",
        detect_next_pages,
        "Link",
        (),
        (_p(rf"\brouter\.(?:push|replace)\(\s*{_S}"),),
    ),
    Framework(
        "vue-router",
        detect_vue_router,
        "router-link|RouterLink",
        (
            _p(rf"\bto\s*=\s*{_S}"),
            _p(rf"\bto\s*=\s*\"\s*{_S}"),
            _p(rf"\bto\s*=\s*\"\s*\{{\s*path\s*:\s*{_S}"),
        ),
        (
            _p(rf"\brouter\.(?:push|replace)\(\s*{_S}"),
            _p(rf"\brouter\.(?:push|replace)\(\s*\{{\s*path\s*:\s*{_S}"),
        ),
    ),
    Framework(
        "angular-routes",
        detect_angular_routes,
        "a|button",
        (
            _p(r"""\brouterLink\s*=\s*"(/[^"]*)\""""),
            _p(rf"\[routerLink\]\s*=\s*\"\s*(?:\[\s*)?{_S}(?P<array>)"),
        ),
        (
            _p(rf"\bnavigate\(\s*\[\s*{_S}(?P<array>)"),
            _p(rf"\bnavigateByUrl\(\s*{_S}"),
        ),
    ),
    Framework(
        "sveltekit",
        detect_sveltekit,
        "a",
        (),
        (_p(rf"\bgoto\(\s*{_S}"),),
    ),
)


def detect_frameworks(
    changed: Sequence[str], reader: Reader
) -> list[tuple[Framework, list[Route]]]:
    """Every framework that found at least one route, with its routes."""
    found = ((fw, fw.detect(changed, reader)) for fw in FRAMEWORKS)
    return [(fw, routes) for fw, routes in found if routes]


_CONCAT_TERM = re.compile(rf"\s*\+\s*(?:{_S}|([\w$.]+(?:\([^()]*\))?))")
_ARRAY_TERM = re.compile(rf"\s*,\s*(?:{_S}|([\w$.]+))")
_PLACEHOLDER = "${}"  # an expression whose value is unknown; matches a dynamic segment


def _link_target(match: re.Match[str], text: str) -> str:
    """The first literal of a link, joined with the terms that follow it.

    `"/orders/" + id` and `['/orders', id]` both become `/orders/${}`. A pattern
    with an empty `array` group after its literal reads the comma-separated
    elements of an array; an argument after the closing bracket is not a term.
    """
    target = match.group(1)
    array = "array" in match.groupdict()
    term = _ARRAY_TERM if array else _CONCAT_TERM
    pos = match.end()
    while found := term.match(text, pos):
        literal = found.group(1)
        if literal is None:
            target += f"/{_PLACEHOLDER}" if array else _PLACEHOLDER
        else:
            target += f"/{literal.strip('/')}" if array else literal
        pos = found.end()
    return target


def extract_links(frameworks: Sequence[Framework], text: str) -> list[str]:
    """Absolute link targets in `text`, as written (query and hash kept).

    A target built from an array (Angular) or a `+` chain keeps its literal
    parts and shows each expression as `${}`.
    """
    targets: set[str] = set()
    for fw in frameworks:
        for attrs in _tag_attrs(text, fw.link_tags):
            for pattern in fw.link_attrs:
                targets.update(_link_target(m, attrs) for m in pattern.finditer(attrs))
        for pattern in fw.link_calls:
            targets.update(_link_target(m, text) for m in pattern.finditer(text))
    targets.update(_link_target(m, text) for m in _HREF.finditer(text))
    return sorted(t for t in targets if t.startswith("/") and not t.startswith("//"))
