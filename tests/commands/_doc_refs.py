"""Check that files a skill or command doc names resolve the way the doc names them."""

from __future__ import annotations

import re
from pathlib import Path

from _repo_root import REPO_ROOT

_PLUGINS = REPO_ROOT / "plugins"


def _owning_plugin_root(doc: Path) -> Path:
    return _PLUGINS / doc.resolve().relative_to(_PLUGINS).parts[0]


def _ref_resolves(doc: Path, text: str, name: str, subdir: str) -> bool:
    path = re.escape(f"{subdir}/{name}")
    explicit = re.findall(rf"\$\{{CLAUDE_PLUGIN_ROOT\}}/{path}(?![\w-])", text)
    if explicit:
        return (_owning_plugin_root(doc) / subdir / name).exists()
    if re.search(rf"(?<![\w./}}-]){path}(?![\w-])", text):
        return (REPO_ROOT / subdir / name).exists()
    # The doc names the file with no directory (a skill may appear as its
    # `/name` slash command): resolve it under its own plugin.
    if re.search(rf"(?<![\w./}}-])/?{re.escape(name)}(?![\w-])", text):
        return (_owning_plugin_root(doc) / subdir / name).exists()
    return False


def missing_refs(doc: Path, expected: set[str], subdir: str) -> set[str]:
    """Return the names in `expected` that `doc` does not reference, or whose
    reference does not resolve. The first form found decides: a
    `${CLAUDE_PLUGIN_ROOT}/<subdir>/<name>` reference resolves under the plugin
    that owns `doc`; otherwise a bare cwd-relative `<subdir>/<name>` resolves
    under the repo root; otherwise a name with no directory resolves under the
    owning plugin's `<subdir>`."""
    text = doc.read_text(encoding="utf-8")
    return {name for name in expected if not _ref_resolves(doc, text, name, subdir)}
