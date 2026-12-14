"""The /refine-spec work-directory contract.

This module owns the names and shapes of the work-directory files that the
scripts read and write through it, so no other script opens them directly:

- `sources.json`: the sources manifest (see `validate_manifest`).
- `sources/S<n>.txt`: each source's text.
- `panel/<panelist>.out|.err|.skip|.trigger`: plain text the skill writes
  after dispatch; `read_panel` reads them.
- `worktree.json`, `validated.json`, `merges.json`: JSON objects, read and
  written through `load_json` and `write_json`.

`args.txt`, `sources/S<n>.txt.error`, and the worktree snapshots are named
here so every script spells them alike; the scripts that write them
(`classify_spec_input.py`, `fetch_issue.py`, `worktree_diff.py`) own their
content.

Every text file is UTF-8. Each source's `text_path` in `sources.json` is the
POSIX path `sources/<id>.txt`, relative to the work directory `D`. A missing
or malformed file raises `WorkDirError`, whose message is one line naming the
file and `D`. The one exception is `merges.json`, which reads as empty
decisions when missing.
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

# The decision lists `merges.json` may hold; each reads as empty when absent.
_MERGES_LIST_KEYS = ("merges", "kept_separate", "completions")

# JSON files readable and writable through `load_json` and `write_json`.
# Value: what a missing file reads as, or None when a missing file is an error.
_JSON_FILES: dict[str, dict[str, Any] | None] = {
    WORKTREE_FILE: None,
    VALIDATED_FILE: None,
    MERGES_FILE: {key: [] for key in _MERGES_LIST_KEYS},
}

_SOURCE_ID_RE = re.compile(r"[1-9][0-9]*")
_TEXT_PATH_ESCAPES = "text path leaves the work directory"


class WorkDirError(Exception):
    """A work-directory file is missing or malformed; the message is one line."""


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _work_dir_error(work_dir: Path, name: str, reason: str) -> WorkDirError:
    return WorkDirError(f"{name} in work directory {work_dir}: {_one_line(reason)}")


def _is_source_id(value: Any) -> bool:
    return (
        isinstance(value, str)
        and value.startswith("S")
        and _SOURCE_ID_RE.fullmatch(value[1:]) is not None
    )


def _text_path_defect(source: dict[str, Any]) -> str | None:
    """Return why a source's `text_path` is not `sources/<id>.txt`, or None."""
    text_path = source.get("text_path")
    if not isinstance(text_path, str) or not text_path:
        return _TEXT_PATH_ESCAPES
    posix = PurePosixPath(text_path)
    escapes = (
        "\\" in text_path
        or posix.is_absolute()
        or ".." in posix.parts
        or any(":" in part for part in posix.parts)
    )
    if escapes:
        return _TEXT_PATH_ESCAPES
    expected = f"{SOURCES_DIR}/{source.get('id')}.txt"
    if text_path != expected:
        return f"text path must be {expected}"
    return None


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
        if not _is_source_id(source.get("id")):
            return f"source id {source.get('id')} is not S<n>"
        if source.get("kind") not in SOURCE_KINDS:
            return f"unknown kind {source.get('kind')}"
        if source.get("load") not in SOURCE_LOADS:
            return f"unknown load {source.get('load')}"
        if not isinstance(source.get("label"), str):
            return f"source {source['id']} has no label"
        text_path_defect = _text_path_defect(source)
        if text_path_defect is not None:
            return text_path_defect
    expected_ids = [f"S{n}" for n in range(1, len(sources) + 1)]
    if [source["id"] for source in sources] != expected_ids:
        return "source ids must run S1, S2, ..."
    return None


def validate_manifest(work_dir: Path | str, manifest: Any) -> None:
    """Raise `WorkDirError` when `manifest` is not a well-formed sources manifest."""
    defect = _manifest_defect(manifest)
    if defect is not None:
        raise _work_dir_error(Path(work_dir), SOURCES_FILE, defect)


def _read_text(work_dir: Path, relative: str) -> str | None:
    try:
        return (work_dir / relative).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise _work_dir_error(
            work_dir, relative, f"unreadable ({type(exc).__name__})"
        ) from exc


def _write_text(work_dir: Path, relative: str, text: str) -> None:
    path = work_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _checked_text_path(work_dir: Path, source: dict[str, Any]) -> str:
    defect = _text_path_defect(source)
    if defect is not None:
        raise _work_dir_error(work_dir, SOURCES_FILE, defect)
    return source["text_path"]


def write_sources(
    work_dir: Path | str, manifest: dict[str, Any], texts: dict[str, str]
) -> None:
    """Write `sources.json` and one text file per entry of `texts` (id -> text).

    A source loaded later (`load` of `pdf` or `issue`) has no entry here; its
    loading step writes the text with `write_source_text`.
    """
    work_dir = Path(work_dir)
    validate_manifest(work_dir, manifest)
    sources_by_id = {source["id"]: source for source in manifest["sources"]}
    for source_id in texts:
        if source_id not in sources_by_id:
            raise _work_dir_error(
                work_dir, SOURCES_FILE, f"text given for unknown source {source_id}"
            )
    for source_id, text in texts.items():
        _write_text(work_dir, sources_by_id[source_id]["text_path"], text)
    _write_text(work_dir, SOURCES_FILE, _dump(manifest))


def load_sources(work_dir: Path | str) -> dict[str, Any]:
    """Read and shape-check `sources.json`."""
    work_dir = Path(work_dir)
    raw = _read_text(work_dir, SOURCES_FILE)
    if raw is None:
        raise _work_dir_error(work_dir, SOURCES_FILE, "is missing")
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise _work_dir_error(work_dir, SOURCES_FILE, "not valid JSON") from exc
    validate_manifest(work_dir, manifest)
    return manifest


def source_text(work_dir: Path | str, source: dict[str, Any]) -> str | None:
    """Return a source's text, or None when its text file does not exist."""
    work_dir = Path(work_dir)
    return _read_text(work_dir, _checked_text_path(work_dir, source))


def write_source_text(work_dir: Path | str, source: dict[str, Any], text: str) -> None:
    """Write a source's text to its manifest `text_path`."""
    work_dir = Path(work_dir)
    _write_text(work_dir, _checked_text_path(work_dir, source), text)


def read_panel(work_dir: Path | str) -> dict[str, dict[str, str | None]]:
    """Map each panelist name to its `output`, `error`, `skip`, and `trigger` text.

    A key is None when that panelist has no such file. Files with any other
    extension are ignored. `output` keeps the raw text; the other three drop
    surrounding whitespace.
    """
    work_dir = Path(work_dir)
    panel_dir = work_dir / PANEL_DIR
    panel: dict[str, dict[str, str | None]] = {}
    if not panel_dir.is_dir():
        return panel
    for path in sorted(panel_dir.iterdir()):
        key = PANEL_EXTENSIONS.get(path.suffix)
        if key is None or not path.is_file():
            continue
        text = _read_text(work_dir, f"{PANEL_DIR}/{path.name}")
        if text is None:
            continue
        entry = panel.setdefault(path.stem, dict.fromkeys(PANEL_EXTENSIONS.values()))
        entry[key] = text if key == "output" else text.strip()
    return panel


def _checked_merges(work_dir: Path, value: dict[str, Any]) -> dict[str, Any]:
    for key in value:
        if key not in _MERGES_LIST_KEYS:
            raise _work_dir_error(work_dir, MERGES_FILE, f"unknown key {key}")
    result = {key: value.get(key, []) for key in _MERGES_LIST_KEYS}
    for key, decisions in result.items():
        if not isinstance(decisions, list):
            raise _work_dir_error(work_dir, MERGES_FILE, f"{key} must be a JSON list")
    return result


def _checked_json(work_dir: Path, name: str, value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        json_type = "list" if isinstance(value, list) else type(value).__name__
        raise _work_dir_error(
            work_dir, name, f"holds a JSON {json_type} instead of an object"
        )
    return _checked_merges(work_dir, value) if name == MERGES_FILE else value


def _require_json_name(name: str) -> None:
    if name not in _JSON_FILES:
        raise ValueError(f"{name} is not a work-directory JSON file")


def load_json(work_dir: Path | str, name: str) -> dict[str, Any]:
    """Read a work-directory JSON object; a missing `merges.json` reads as empty."""
    _require_json_name(name)
    work_dir = Path(work_dir)
    raw = _read_text(work_dir, name)
    if raw is None:
        missing_default = _JSON_FILES[name]
        if missing_default is None:
            raise _work_dir_error(work_dir, name, "is missing")
        return json.loads(json.dumps(missing_default))
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise _work_dir_error(work_dir, name, "not valid JSON") from exc
    return _checked_json(work_dir, name, value)


def write_json(work_dir: Path | str, name: str, value: dict[str, Any]) -> None:
    """Write a work-directory JSON object, refusing what `load_json` would refuse."""
    _require_json_name(name)
    work_dir = Path(work_dir)
    _write_text(work_dir, name, _dump(_checked_json(work_dir, name, value)))
