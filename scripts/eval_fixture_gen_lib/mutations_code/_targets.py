"""What every family builds a planted-defect target from: the defect type and its helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..core import RenameIdentifier, Target
from ._site_table import TableSite
from ._sites import line_of

_AGENT_FILE = "plugins/dev-team/agents/{lens}.md"
_OWASP_FILE = "plugins/dev-team/knowledge/owasp-detection.md"


@dataclass(frozen=True)
class Defect:
    """A defect class one lens's contract names, and how a correct review words it.

    `keywords` are words any correct report of the defect contains, `|`-separated.
    `section` is the contract heading in the lens's agent file; `knowledge` is an
    extra heading in the OWASP file the label also derives from.
    """

    name: str
    lens: str
    summary: str
    keywords: str
    severities: tuple[str, ...]
    section: str
    knowledge: str | None = None
    in_readme: bool = False

    @property
    def provenance(self) -> str:
        sources = [f"{_AGENT_FILE.format(lens=self.lens)} § {self.section}"]
        if self.knowledge:
            sources.append(f"{_OWASP_FILE} § {self.knowledge}")
        return "Contract: " + "; ".join(sources) + "."


def changed_line(text: str, site: TableSite) -> int:
    """The first line the site changes: its start, past any leading lines it keeps."""
    kept = 0
    for before, after in zip(site.old.split("\n"), site.new.split("\n"), strict=False):
        if before != after:
            break
        kept += 1
    return line_of(text, site.old) + kept


def rename_target(code: str, rename: tuple[str, str, str], text: str) -> Target:
    """The clean rename of a local, blocked when `text` already uses the new name."""
    scope, old, new = rename
    summary = f"`{old}` of {scope} renamed to `{new}`"
    if re.search(rf"\b{re.escape(new)}\b", text):
        return Target(summary, blocked=f"{code} already uses the name `{new}`")
    return Target(summary, edits=(RenameIdentifier(old, new),))
