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
intercepting routes (`(.)x`, `(..)x`, `(...)x`) yield no route. A React Router
screen is the innermost component its `element` renders (`<RequireAuth><Orders
/></RequireAuth>` gives `Orders`); a route that renders `Navigate` or `Redirect`
is no screen; a `lazy` route's screen is the module it imports. A screen
imported through a barrel resolves to the file that declares it. Quotes: a `'`
or `"` right after a word character (`Don't`) is text, and a `'` or `"` string
ends at its line, so markup text cannot pair with a later quote. `//` in markup
text (a bare URL) still reads as a comment start.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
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
_QUOTED = r"""["'`]([^"'`]+)["'`]"""

_IMPORT_FROM = re.compile(
    r"""\bimport\s+(?:type\s+)?(?:(\w+)\s*,?\s*)?(?:\{([^{}]*)\}\s*)?from\s*["']([^"']+)["']"""
)
_IMPORT_ANY = re.compile(
    r"""\b(?:from|import|require)\s*\(?\s*["']([^"']+)["']|\btemplateUrl\s*:\s*["']([^"']+)["']"""
)


def as_route_path(raw: str) -> str:
    """`login` and `/login/` both become `/login`; the empty path is `/`."""
    return "/" + raw.strip().strip("/")


def resolve_import(from_file: str, spec: str, reader: Reader) -> str | None:
    """The repository path a relative or aliased import points at, or None.

    `@/` is `src/` (Vite, Vue) or the repository root (Next without `src/`);
    SvelteKit's `$lib/` is `src/lib/`.
    """
    if spec.startswith("@/"):
        rest = spec.removeprefix("@/")
        bases = ["src/" + rest, rest]
    elif spec.startswith("$lib/"):
        bases = ["src/lib/" + spec.removeprefix("$lib/")]
    elif spec.startswith("."):
        bases = [posixpath.normpath(posixpath.join(posixpath.dirname(from_file), spec))]
    else:
        return None
    candidates = [
        candidate
        for base in bases
        for candidate in (
            base,
            *(base + ext for ext in _RESOLVE_EXTS),
            *(f"{base}/index{ext}" for ext in _RESOLVE_EXTS),
        )
    ]
    return next((c for c in candidates if reader.exists(c)), None)


def imported_files(path: str, text: str, reader: Reader) -> set[str]:
    """Every repository file `text` (the content of `path`) imports or loads."""
    specs = {m.group(1) or m.group(2) for m in _IMPORT_ANY.finditer(text)}
    resolved = {resolve_import(path, s, reader) for s in specs}
    return {r for r in resolved if r and r != path}


def _imports_by_name(text: str) -> dict[str, tuple[str, str]]:
    """Bound name -> (module specifier, the name the module exports it as),
    for default and named imports; a default import's exported name is
    `default`."""
    names: dict[str, tuple[str, str]] = {}
    for default, named, spec in _IMPORT_FROM.findall(text):
        if default:
            names[default] = (spec, "default")
        for part in filter(None, (n.strip() for n in named.split(","))):
            exported, _, bound = part.partition(" as ")
            names[(bound or exported).strip()] = (spec, exported.strip())
    return names


def _opens_string(text: str, i: int) -> bool:
    """Whether the quote at `i` starts a string. A `'` or `"` right after a word
    character is text (`Don't`, `We're`): no JS string starts there."""
    ch = text[i]
    if ch == "`":
        return True
    return ch in "'\"" and not (i and (text[i - 1].isalnum() or text[i - 1] == "_"))


def _attrs_at(text: str, start: int) -> str:
    """The attribute text of the tag whose name ends at `start`, braces and quotes aware.

    A `<` outside braces and quotes starts the next tag, so it ends this one too.
    """
    i = start
    depth, quote = 0, ""
    while i < len(text):
        ch = text[i]
        if quote:
            # As in _skip_literal: only a template literal spans lines.
            quote = "" if ch == quote or (ch in "\r\n" and quote != "`") else quote
        elif ch in "\"'`" and _opens_string(text, i):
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
    """The attribute text of each `<name ...>` tag.

    A tag inside an earlier tag's attribute text is not read again, so the
    total scan stays linear even when a tag never closes.
    """
    scanned_to = 0
    for match in re.finditer(rf"<(?:{names})\b", text):
        if match.start() < scanned_to:
            continue
        attrs = _attrs_at(text, match.end())
        scanned_to = match.end() + len(attrs)
        yield attrs


_REEXPORT = re.compile(r"""\bexport\s*\{([^{}]*)\}\s*from\s*["']([^"']+)["']""")
_REEXPORT_ALL = re.compile(r"""\bexport\s*\*\s*from\s*["']([^"']+)["']""")
_DECLARATION = re.compile(
    r"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|var)"
    r"\s+([A-Za-z_$][\w$]*)"
)
# `const X = lazy(() => import("x"))`, or Vue's `const X = () => import("x")`.
_LAZY_BINDING = re.compile(
    r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:(?:React\.)?lazy\(\s*)?"
    r"""\(\s*\)\s*=>\s*import\(\s*["']([^"']+)["']"""
)
_MAX_BARREL_HOPS = 8


@dataclass(frozen=True)
class _Module:
    """What one file binds and exports, read in one pass over its text."""

    imports: dict[str, tuple[str, str]]  # see _imports_by_name
    lazy: dict[str, str]  # bound name -> the module its lazy binding imports
    declared: frozenset[str]  # names declared with `export`
    reexports: dict[str, tuple[str, str]]  # exported name -> (spec, source name)
    starred: tuple[str, ...]  # the specs of `export * from`


@lru_cache(maxsize=256)
def _module(text: str) -> _Module:
    """`text` indexed once, so a file with many routes, or a barrel many routes
    pass through, is not rescanned per route. A reader returns the same string
    object for a file each time, so a cache hit compares no text."""
    lazy: dict[str, str] = {}
    for name, spec in _LAZY_BINDING.findall(text):
        lazy.setdefault(name, spec)  # the first binding, as a search finds it
    reexports: dict[str, tuple[str, str]] = {}
    for names, spec in _REEXPORT.findall(text):  # the last one wins, as in JS
        for part in filter(None, (n.strip() for n in names.split(","))):
            source, _, exported = (s.strip() for s in part.partition(" as "))
            reexports[exported or source] = (spec, source)
    return _Module(
        _imports_by_name(text),
        lazy,
        frozenset(_DECLARATION.findall(text)),
        reexports,
        tuple(_REEXPORT_ALL.findall(text)),
    )


def _through_barrels(
    file: str, name: str, reader: Reader, *, is_default: bool = False
) -> str:
    """The file that declares `name`, following re-exports from `file`. With
    `is_default`, `name` is the bound name of a default import, and a barrel's
    `export { default } from` or `export { X as default } from` is followed."""
    seen = {file}
    for _ in range(_MAX_BARREL_HOPS):
        module = _module(reader.read(file) or "")
        lazy = module.lazy.get(name)
        if lazy is not None:  # `export const X = lazy(() => import("./X"))`
            target = resolve_import(file, lazy, reader)
        elif name in module.declared:
            return file
        elif is_default and "default" in module.reexports:
            spec, source = module.reexports["default"]
            target = resolve_import(file, spec, reader)
            if source != "default":  # `export { X as default }`: look for X
                name, is_default = source, False
        else:
            target, name = _reexport_target(file, module, name, reader)
        if target is None or target in seen:
            return file
        seen.add(target)
        file = target
    return file


def _reexport_target(
    file: str, module: _Module, name: str, reader: Reader
) -> tuple[str | None, str]:
    """(the file `file` re-exports `name` from, the name to look for there): a
    named re-export, else the first `export *` source that declares it.
    `export { Inner as X }` is looked up as `Inner`; `export { default as X }`
    keeps `X`."""
    if name in module.reexports:
        spec, source = module.reexports[name]
        next_name = name if source == "default" else source
        return resolve_import(file, spec, reader), next_name
    starred = (resolve_import(file, s, reader) for s in module.starred)
    found = next(
        (t for t in starred if t and name in _module(reader.read(t) or "").declared),
        None,
    )
    return found, name


def _screen_file(
    defined_in: str, name: str | None, spec: str | None, reader: Reader
) -> str | None:
    """Resolve a route's component, named (through the file's imports and any
    re-exporting barrels) or imported inline."""
    if not name:
        return resolve_import(defined_in, spec, reader) if spec else None
    module = _module(reader.read(defined_in) or "")
    named_spec, exported = module.imports.get(name) or (module.lazy.get(name), name)
    resolved = resolve_import(defined_in, named_spec, reader) if named_spec else None
    if resolved is None:
        return None
    if exported == "default":  # looked up under the name it is bound to
        return _through_barrels(resolved, name, reader, is_default=True)
    return _through_barrels(resolved, exported, reader)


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
_JSX_COMPONENT = re.compile(r"""\bComponent\s*=\s*\{\s*([A-Z]\w*)""")
_JSX_ELEMENT = re.compile(r"\belement\s*=\s*\{")
_ROUTE_TAG = re.compile(r"<Route\b|</Route\s*>")
_RR_PATH = re.compile(r"""\bpath\s*:\s*["']([^"']*)["']""")
_RR_INDEX = re.compile(r"\bindex\s*:\s*true\b")
_RR_COMPONENT = re.compile(r"""\bComponent\s*:\s*([A-Z]\w*)""")
_RR_ELEMENT = re.compile(r"\belement\s*:\s*(?=<)")
# One JSX tag: closing slash, name, attributes (a trailing `/` self-closes). Nested `{...}` is
# flattened first, so `>` in an attribute expression does not end the tag.
_JSX_TAG = re.compile(r"<\s*(/?)\s*([A-Za-z][\w.]*)([^<>]*)>")
# Elements that send the user elsewhere; a route that renders one is no screen.
_REDIRECTS = frozenset({"Navigate", "Redirect"})


def _flatten_braces(text: str) -> str:
    """`text` with every `{...}` block replaced by a space."""
    kept: list[str] = []
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            if depth == 1:
                kept.append(" ")
        elif ch == "}" and depth:
            depth -= 1
        elif not depth:
            kept.append(ch)
    return "".join(kept)


def _rendered(jsx: str) -> str | None:
    """The screen component an element expression renders, or None.

    The screen is the last capitalised element of the outermost JSX element, so
    a wrapper (`<RequireAuth><Orders /></RequireAuth>`) gives `Orders`. Attribute
    expressions (`fallback={<Spin />}`) are not read. A redirect renders no screen.
    """
    names: list[str] = []
    depth = 0
    for tag in _JSX_TAG.finditer(_flatten_braces(jsx)):
        closing, name, attrs = tag.groups()
        self_closing = attrs.rstrip().endswith("/")
        if closing:
            depth -= 1
            if depth <= 0:
                break
            continue
        if name[0].isupper():
            names.append(name)
        if not self_closing:
            depth += 1
        elif depth == 0:
            break
    if not names or names[-1] in _REDIRECTS:
        return None
    return names[-1]


def _jsx_element_component(attrs: str) -> str | None:
    found = _JSX_ELEMENT.search(attrs)
    if found is None:
        named = _JSX_COMPONENT.search(attrs)
        return named.group(1) if named else None
    depth, i = 1, found.end()
    while i < len(attrs) and depth:
        depth += {"{": 1, "}": -1}.get(attrs[i], 0)
        i += 1
    return _rendered(attrs[found.end() : i - 1 if not depth else i])


def _object_element_component(own: str) -> str | None:
    found = _RR_ELEMENT.search(own)
    if found is None:
        named = _RR_COMPONENT.search(own)
        return named.group(1) if named else None
    return _rendered(own[found.end() :])


_RR_CHILDREN = re.compile(r"\bchildren\s*:")
_RR_LAZY = re.compile(
    r"""\blazy\s*[:=]\s*\{?\s*\(\s*\)\s*=>\s*import\(\s*["']([^"']+)["']"""
)


@dataclass
class _RouteNode:
    """One React Router route as written, before nesting is resolved."""

    raw: str | None  # the `path` as written; None for an index or pathless route
    index: bool
    component: str | None
    parent: int | None  # the enclosing route's position in the node list
    has_children: bool = False
    lazy: str | None = None  # the module a `lazy` route imports


def _join_path(parent: str, raw: str) -> str:
    return as_route_path(raw if raw.startswith("/") else f"{parent}/{raw}")


def _jsx_route_nodes(text: str) -> list[_RouteNode]:
    nodes: list[_RouteNode] = []
    open_tags: list[int] = []
    scanned_to = 0  # as in _tag_attrs: a tag inside another's attributes is skipped
    for tag in _ROUTE_TAG.finditer(text):
        if tag.start() < scanned_to:
            continue
        if tag.group().startswith("</"):
            if open_tags:
                open_tags.pop()
            continue
        attrs = _attrs_at(text, tag.end())
        scanned_to = tag.end() + len(attrs)
        found = _JSX_PATH.search(attrs)
        component = _jsx_element_component(attrs)
        parent = open_tags[-1] if open_tags else None
        if parent is not None:
            nodes[parent].has_children = True
        lazy = _RR_LAZY.search(attrs)
        nodes.append(
            _RouteNode(
                raw=found.group(1) if found else None,
                index=bool(re.search(r"\bindex\b", attrs)),
                component=component,
                parent=parent,
                lazy=lazy.group(1) if lazy else None,
            )
        )
        if not attrs.rstrip().endswith("/"):
            open_tags.append(len(nodes) - 1)
    return nodes


_BLOCK_OPEN, _BLOCK_CLOSE = "/*", "*/"
_HTML_OPEN, _HTML_CLOSE = "<!--", "-->"
_COMMENT_STARTS = ("//", _BLOCK_OPEN, _HTML_OPEN)


_LINE_END = re.compile(r"[\r\n]")


def _skip_literal(text: str, start: int, last_close: int) -> int:
    """The position after the string or comment that starts at `start`, or `start`.

    `\\//` (an escaped slash in a regex literal) starts no comment. A `<!--`
    with no `-->` after it (`/^<!--/`, `a<!--b`) is code; `last_close` is
    `text.rfind("-->")`, so that check costs nothing per marker. A lone `\\r`
    ends a line, as in JavaScript.
    """
    if start and text[start - 1] == "\\":
        return start
    if text.startswith("//", start):
        end = _LINE_END.search(text, start)
        return len(text) if end is None else end.start()
    if text.startswith(_BLOCK_OPEN, start):
        end = text.find(_BLOCK_CLOSE, start + len(_BLOCK_OPEN))
        return len(text) if end < 0 else end + len(_BLOCK_CLOSE)
    body = start + len(_HTML_OPEN)
    if text.startswith(_HTML_OPEN, start) and last_close >= body:
        return text.find(_HTML_CLOSE, body) + len(_HTML_CLOSE)
    quote = text[start]
    if quote not in "\"'`" or not _opens_string(text, start):
        return start
    # Only a template literal spans lines; a lone apostrophe in markup text
    # (`Don't`) then ends at its line instead of pairing with a later quote.
    stops = quote if quote == "`" else quote + "\r\n"
    i = start + 1
    while i < len(text) and text[i] not in stops:
        i += 2 if text[i] == "\\" else 1
    return i + 1 if i < len(text) and text[i] == quote else i


def _blank(comment: str) -> str:
    """A comment's replacement: its line breaks only, so line numbers hold."""
    return "\n" * comment.count("\n") or " "


def strip_comments(text: str) -> str:
    """`text` without `//`, `/* */`, and `<!-- -->` comments; strings are kept.

    A `'` or `"` that does not close on its line (an apostrophe in markup text)
    hides the comments after it on that line, which are then kept.
    """
    last_close = text.rfind(_HTML_CLOSE)
    kept: list[str] = []
    start = i = 0
    while i < len(text):
        end = _skip_literal(text, i, last_close)
        if end == i:
            i += 1
            continue
        if text.startswith(_COMMENT_STARTS, i):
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
    last_close = text.rfind(_HTML_CLOSE)
    blocks: list[tuple[int | None, list[str]]] = []
    open_blocks: list[int] = []
    i = 0
    while i < len(text):
        skipped = _skip_literal(text, i, last_close)
        if skipped != i:
            if open_blocks and not text.startswith(_COMMENT_STARTS, i):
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
    nodes: list[_RouteNode] = []
    # Per block, the node of the innermost route block at or around it. Outer
    # blocks come first, so a parent's entry is always there.
    nearest: list[int | None] = []
    for parent, own in _brace_blocks(text):
        parent_node = nearest[parent] if parent is not None else None
        found = _RR_PATH.search(own)
        index = bool(_RR_INDEX.search(own))
        if not (found or index):
            nearest.append(parent_node)
            continue
        component = _object_element_component(own)
        if parent_node is not None:
            nodes[parent_node].has_children = True
        nearest.append(len(nodes))
        nodes.append(
            _RouteNode(
                raw=found.group(1) if found else None,
                index=index,
                component=component,
                parent=parent_node,
                has_children=bool(_RR_CHILDREN.search(own)),
                lazy=lazy.group(1) if (lazy := _RR_LAZY.search(own)) else None,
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
        Route(path, _screen_file(file, node.component, node.lazy, reader), file)
        for node, path in zip(nodes, paths, strict=True)
        if (node.component or node.lazy)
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
    r"""\bpath\s*:\s*["']([^"']*)["'](?:(?!\bpath\s*:)[^{}]|\{[^{}]*\})*?\b(?:component|loadComponent)\s*:\s*"""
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


def _file_routes(
    changed: Sequence[str], pattern: re.Pattern[str], *, index_is_folder: bool = False
) -> list[Route]:
    """One route per changed file that `pattern` matches. With
    `index_is_folder` (Next's pages router), a last segment `index` is its
    folder's route; elsewhere a folder named index is the route `/index`."""
    routes = []
    for path in changed:
        match = pattern.match(path)
        if match:
            raw = [s for s in (match.group(1) or "").split("/") if s]
            if any(_NOT_A_ROUTE_SEGMENT.match(s) for s in raw):
                continue  # a parallel slot or an intercepting route
            segments = [s for s in raw if not (s.startswith("(") and s.endswith(")"))]
            if index_is_folder and segments and segments[-1] == "index":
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
    if not _uses_next(reader):
        return []
    return _file_routes(changed, _NEXT_PAGES, index_is_folder=True)


def detect_sveltekit(changed: Sequence[str], reader: Reader) -> list[Route]:
    return _file_routes(changed, _SVELTEKIT)


# -- link forms ----------------------------------------------------------------


_HREF = re.compile(
    rf"\bhref\s*=\s*\{{?\s*{_QUOTED}"
)  # <a href>, Next <Link href>, SvelteKit anchors

FRAMEWORKS = (
    Framework(
        "react-router",
        detect_react_router,
        "Link|NavLink|Navigate",
        (re.compile(rf"\bto\s*=\s*\{{?\s*{_QUOTED}"),),
        (re.compile(rf"\bnavigate\(\s*{_QUOTED}"),),
    ),
    Framework(
        "next-app",
        detect_next_app,
        "Link",
        (),
        (re.compile(rf"\brouter\.(?:push|replace)\(\s*{_QUOTED}"),),
    ),
    Framework(
        "next-pages",
        detect_next_pages,
        "Link",
        (),
        (re.compile(rf"\brouter\.(?:push|replace)\(\s*{_QUOTED}"),),
    ),
    Framework(
        "vue-router",
        detect_vue_router,
        "router-link|RouterLink",
        (
            re.compile(rf"\bto\s*=\s*{_QUOTED}"),
            re.compile(rf"\bto\s*=\s*\"\s*{_QUOTED}"),
            re.compile(rf"\bto\s*=\s*\"\s*\{{\s*path\s*:\s*{_QUOTED}"),
        ),
        (
            re.compile(rf"\brouter\.(?:push|replace)\(\s*{_QUOTED}"),
            re.compile(rf"\brouter\.(?:push|replace)\(\s*\{{\s*path\s*:\s*{_QUOTED}"),
        ),
    ),
    Framework(
        "angular-routes",
        detect_angular_routes,
        "a|button",
        (
            re.compile(r"""\brouterLink\s*=\s*"(/[^"]*)\""""),
            re.compile(rf"\[routerLink\]\s*=\s*\"\s*(?:\[\s*)?{_QUOTED}(?P<array>)"),
        ),
        (
            re.compile(rf"\bnavigate\(\s*\[\s*{_QUOTED}(?P<array>)"),
            re.compile(rf"\bnavigateByUrl\(\s*{_QUOTED}"),
        ),
    ),
    Framework(
        "sveltekit",
        detect_sveltekit,
        "a",
        (),
        (re.compile(rf"\bgoto\(\s*{_QUOTED}"),),
    ),
)


def detect_frameworks(
    changed: Sequence[str], reader: Reader
) -> list[tuple[Framework, list[Route]]]:
    """Every framework that found at least one route, with its routes."""
    found = ((fw, fw.detect(changed, reader)) for fw in FRAMEWORKS)
    return [(fw, routes) for fw, routes in found if routes]


_CONCAT_TERM = re.compile(rf"\s*\+\s*(?:{_QUOTED}|([\w$.]+(?:\([^()]*\))?))")
_ARRAY_TERM = re.compile(rf"\s*,\s*(?:{_QUOTED}|([\w$.]+))")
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
        part = _PLACEHOLDER if literal is None else literal
        if array:  # elements are path segments: one slash between each
            target = f"{target.rstrip('/')}/{part.strip('/')}"
        else:
            target += part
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
