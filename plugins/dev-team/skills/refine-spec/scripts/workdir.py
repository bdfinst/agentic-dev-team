"""The /refine-spec work-directory contract.

One module owns every file name and shape in the work directory `D`; no other
script opens these files directly. The layout:

- `args.txt`: the argument as typed.
- `sources.json`: the sources manifest (see `validate_manifest`).
- `sources/S<n>.txt`: each source's text; `sources/S<n>.txt.error` holds a
  failed fetch's cause (line 1) and remedy (line 2).
- `panel/<panelist>.out|.err|.skip|.trigger`: plain text the skill writes
  after dispatch.
- `worktree-before.json`, `worktree-after.json`, `worktree.json`,
  `validated.json`, `merges.json`: JSON objects.

Every text file is UTF-8 and every path inside JSON is a POSIX path relative
to `D`. A missing or malformed file raises `WorkDirError`, whose message is
one line naming the file and `D`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

ARGS_FILE = "args.txt"
SOURCES_FILE = "sources.json"
SOURCES_DIR = "sources"
PANEL_DIR = "panel"
WORKTREE_BEFORE_FILE = "worktree-before.json"
WORKTREE_AFTER_FILE = "worktree-after.json"
WORKTREE_FILE = "worktree.json"
VALIDATED_FILE = "validated.json"
MERGES_FILE = "merges.json"

# Allowed values for a source's `kind` and `load`: the single table both the
# writer and the reader check against.
SOURCE_KINDS = ("inline", "file", "issue")
SOURCE_LOADS = ("none", "pdf", "issue")

# Panel result files: extension -> key in the `read_panel` result.
PANEL_EXTENSIONS = {
    ".out": "output",
    ".err": "error",
    ".skip": "skip",
    ".trigger": "trigger",
}

# JSON files readable through `load_json`, and what a missing one means.
# `None` means a missing file is an error.
_JSON_FILES: dict[str, dict[str, Any] | None] = {
    WORKTREE_BEFORE_FILE: None,
    WORKTREE_AFTER_FILE: None,
    WORKTREE_FILE: None,
    VALIDATED_FILE: None,
    MERGES_FILE: {"merges": [], "kept_separate": [], "completions": []},
}
_MERGES_LIST_KEYS = ("merges", "kept_separate", "completions")

_SOURCE_ID_RE = re.compile(r"^S[1-9][0-9]*$")


class WorkDirError(Exception):
    """A work-directory file is missing or malformed; the message is one line."""


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _fail(work_dir: Path | str, name: str, reason: str) -> WorkDirError:
    return WorkDirError(f"{name} in work directory {work_dir}: {_one_line(reason)}")


def _text_path_is_inside(text_path: Any) -> bool:
    if not isinstance(text_path, str) or not text_path or "\\" in text_path:
        return False
    posix = PurePosixPath(text_path)
    return not posix.is_absolute() and ".." not in posix.parts


def _manifest_defect(manifest: Any) -> str | None:
    """Return the first shape defect of a sources manifest, or None."""
    if not isinstance(manifest, dict):
        return "must be a JSON object"
    if not isinstance(manifest.get("slug_hint"), str):
        return "missing slug_hint"
    rerun = manifest.get("rerun")
    if not isinstance(rerun, str) or not rerun.strip():
        return "missing rerun"
    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        return "no sources"
    for source in sources:
        if not isinstance(source, dict):
            return "source must be a JSON object"
        source_id = source.get("id")
        if not isinstance(source_id, str) or not _SOURCE_ID_RE.match(source_id):
            return f"source id {source_id} is not S<n>"
        if source.get("kind") not in SOURCE_KINDS:
            return f"unknown kind {source.get('kind')}"
        if source.get("load") not in SOURCE_LOADS:
            return f"unknown load {source.get('load')}"
        if not isinstance(source.get("label"), str):
            return f"source {source_id} has no label"
        if not _text_path_is_inside(source.get("text_path")):
            return "text path leaves the work directory"
    expected = [f"S{n}" for n in range(1, len(sources) + 1)]
    if [source["id"] for source in sources] != expected:
        return "source ids must run S1, S2, ..."
    return None


def validate_manifest(work_dir: Path | str, manifest: Any) -> None:
    """Raise `WorkDirError` when `manifest` is not a well-formed sources manifest."""
    defect = _manifest_defect(manifest)
    if defect is not None:
        raise _fail(work_dir, SOURCES_FILE, defect)


def _read_text(work_dir: Path, relative: str) -> str | None:
    path = work_dir / relative
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise _fail(work_dir, relative, f"unreadable ({type(exc).__name__})") from exc


def _write_text(work_dir: Path, relative: str, text: str) -> None:
    path = work_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_sources(
    work_dir: Path | str, manifest: dict[str, Any], texts: dict[str, str]
) -> None:
    """Write `sources.json` and one text file per entry of `texts` (id -> text).

    A source loaded later (`load` of `pdf` or `issue`) has no entry here; its
    loading step writes the text to the manifest's `text_path`.
    """
    root = Path(work_dir)
    validate_manifest(root, manifest)
    known = {source["id"]: source for source in manifest["sources"]}
    for source_id, text in texts.items():
        if source_id not in known:
            raise _fail(root, SOURCES_FILE, f"text given for unknown source {source_id}")
        _write_text(root, known[source_id]["text_path"], text)
    _write_text(root, SOURCES_FILE, _dump(manifest))


def load_sources(work_dir: Path | str) -> dict[str, Any]:
    """Read and shape-check `sources.json`."""
    root = Path(work_dir)
    raw = _read_text(root, SOURCES_FILE)
    if raw is None:
        raise _fail(root, SOURCES_FILE, "is missing")
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise _fail(root, SOURCES_FILE, "not valid JSON") from exc
    validate_manifest(root, manifest)
    return manifest


def source_text(work_dir: Path | str, source: dict[str, Any]) -> str | None:
    """Return a source's text, or None when its text file does not exist."""
    root = Path(work_dir)
    if not _text_path_is_inside(source.get("text_path")):
        raise _fail(root, SOURCES_FILE, "text path leaves the work directory")
    return _read_text(root, source["text_path"])


def write_source_text(work_dir: Path | str, source: dict[str, Any], text: str) -> None:
    """Write a source's text to its manifest `text_path`."""
    root = Path(work_dir)
    if not _text_path_is_inside(source.get("text_path")):
        raise _fail(root, SOURCES_FILE, "text path leaves the work directory")
    _write_text(root, source["text_path"], text)


def read_panel(work_dir: Path | str) -> dict[str, dict[str, str | None]]:
    """Map each panelist name to its `output`, `error`, `skip`, and `trigger` text.

    A key is None when that panelist has no such file. Files with any other
    extension are ignored. `output` keeps the raw text; the other three drop
    surrounding whitespace.
    """
    root = Path(work_dir)
    panel_dir = root / PANEL_DIR
    panel: dict[str, dict[str, str | None]] = {}
    if not panel_dir.is_dir():
        return panel
    for path in sorted(panel_dir.iterdir()):
        key = PANEL_EXTENSIONS.get(path.suffix)
        if key is None or not path.is_file():
            continue
        text = _read_text(root, f"{PANEL_DIR}/{path.name}")
        if text is None:
            continue
        entry = panel.setdefault(path.stem, dict.fromkeys(PANEL_EXTENSIONS.values()))
        entry[key] = text if key == "output" else text.strip()
    return panel


def _checked_merges(work_dir: Path, value: dict[str, Any]) -> dict[str, Any]:
    result = {key: value.get(key, []) for key in _MERGES_LIST_KEYS}
    for key, entry in result.items():
        if not isinstance(entry, list):
            raise _fail(work_dir, MERGES_FILE, f"{key} must be a JSON list")
    return result


def load_json(work_dir: Path | str, name: str) -> dict[str, Any]:
    """Read a work-directory JSON object; a missing `merges.json` reads as empty."""
    if name not in _JSON_FILES:
        raise ValueError(f"{name} is not a work-directory JSON file")
    root = Path(work_dir)
    raw = _read_text(root, name)
    if raw is None:
        default = _JSON_FILES[name]
        if default is None:
            raise _fail(root, name, "is missing")
        return json.loads(json.dumps(default))
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise _fail(root, name, "not valid JSON") from exc
    if not isinstance(value, dict):
        kind = "list" if isinstance(value, list) else type(value).__name__
        raise _fail(root, name, f"holds a JSON {kind} instead of an object")
    return _checked_merges(root, value) if name == MERGES_FILE else value


def write_json(work_dir: Path | str, name: str, value: dict[str, Any]) -> None:
    """Write a work-directory JSON object."""
    if name not in _JSON_FILES:
        raise ValueError(f"{name} is not a work-directory JSON file")
    root = Path(work_dir)
    if not isinstance(value, dict):
        raise _fail(root, name, "must be a JSON object")
    _write_text(root, name, _dump(value))
