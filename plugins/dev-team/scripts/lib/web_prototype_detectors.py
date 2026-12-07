"""web_prototype_detectors.py — route and link detection per web framework.

Heuristic regex parsing for `web_prototype_inventory.py`, stdlib only (ADR
0014/0015). One pure function per framework turns the changed files of a
prototype into routes; a per-framework table lists the link forms to look for.
Everything reads through a `Reader`, so the functions run on any file source.

Known limits, by design: a framework is recognised from the files the
prototype changed (plus a root `package.json` for Next), route definitions are
read as flat lists (nested `children` routes are not joined into paths), and
only absolute link targets are followed.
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


def _tag_attrs(text: str, names: str) -> Iterator[str]:
    """The attribute text of each `<name ...>` tag, braces and quotes aware."""
    for match in re.finditer(rf"<(?:{names})\b", text):
        start = i = match.end()
        depth, quote = 0, ""
        while i < len(text):
            ch = text[i]
            if quote:
                quote = "" if ch == quote else quote
            elif ch in "\"'`":
                quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            elif ch == ">" and depth <= 0:
                break
            i += 1
        yield text[start:i]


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
_OBJ_REACT = re.compile(
    r"""(?:\bpath\s*:\s*["']([^"']*)["']|\b(index)\s*:\s*true)[^{}]*?"""
    r"""(?:\belement\s*:\s*<\s*|\bComponent\s*:\s*)([A-Z]\w*)"""
)


def detect_react_router(changed: Sequence[str], reader: Reader) -> list[Route]:
    routes = []
    for path, text in _read_scripts(changed, reader, "react-router"):
        for attrs in _tag_attrs(text, "Route"):
            component = _JSX_COMPONENT.search(attrs)
            if not component:
                continue
            found = _JSX_PATH.search(attrs)
            route = as_route_path(found.group(1)) if found else "/"
            if found or re.search(r"\bindex\b", attrs):
                routes.append(
                    Route(
                        route,
                        _screen_file(path, component.group(1), None, reader),
                        path,
                    )
                )
        for raw, index, name in _OBJ_REACT.findall(text):
            routes.append(
                Route(
                    as_route_path(raw) if not index else "/",
                    _screen_file(path, name, None, reader),
                    path,
                )
            )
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
    except ValueError:
        return False
    deps = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    return "next" in deps


def _file_routes(changed: Sequence[str], pattern: re.Pattern[str]) -> list[Route]:
    routes = []
    for path in changed:
        match = pattern.match(path)
        if match:
            segments = [
                s
                for s in (match.group(1) or "").split("/")
                if s
                and not (s.startswith("(") and s.endswith(")"))
                and not s.startswith("@")
            ]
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
            _p(rf"\[routerLink\]\s*=\s*\"\s*\[?\s*{_S}"),
        ),
        (
            _p(rf"\bnavigate\(\s*\[\s*{_S}"),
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


def extract_links(frameworks: Sequence[Framework], text: str) -> list[str]:
    """Absolute link targets in `text`, as written (query and hash kept)."""
    targets: set[str] = set()
    for fw in frameworks:
        for attrs in _tag_attrs(text, fw.link_tags):
            for pattern in fw.link_attrs:
                targets.update(m.group(1) for m in pattern.finditer(attrs))
        for pattern in fw.link_calls:
            targets.update(m.group(1) for m in pattern.finditer(text))
    targets.update(m.group(1) for m in _HREF.finditer(text))
    return sorted(t for t in targets if t.startswith("/") and not t.startswith("//"))
