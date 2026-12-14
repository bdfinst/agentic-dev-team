"""The shared severity tuples, and the `Defect` type and helpers that site-table families build planted-defect targets from."""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..core import RenameIdentifier, Target
from ._edit import ExactReplace, finding_ids, make_target, mutant_hazard
from ._site_table import TableSite
from ._sites import line_of

ERROR_OR_WARNING = ("error", "warning")
WARNING_OR_SUGGESTION = ("warning", "suggestion")
WARNING = ("warning",)
ERROR = ("error",)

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


def diff_hunks(text: str, site: TableSite) -> list[tuple[str, int, int, int, int]]:
    """The line-diff hunks (opcodes that are not "equal") of the seed against the seed with the site applied."""
    matcher = difflib.SequenceMatcher(
        None,
        text.splitlines(keepends=True),
        text.replace(site.old, site.new, 1).splitlines(keepends=True),
        autojunk=False,
    )
    return [op for op in matcher.get_opcodes() if op[0] != "equal"]


def rename_target(code: str, rename: tuple[str, str, str], text: str) -> Target:
    """The clean rename of a local, blocked when `text` already uses the new name."""
    scope, old, new = rename
    summary = f"`{old}` of {scope} renamed to `{new}`"
    if re.search(rf"\b{re.escape(new)}\b", text):
        return Target(summary, blocked=f"{code} already uses the name `{new}`")
    return Target(summary, edits=(RenameIdentifier(old, new),))


def _blocked_reason(
    path: str, text: str, site: TableSite, occurrences: int, hazard: bool
) -> str | None:
    """Why the site cannot plant one unambiguous defect, or None when it can.

    The site's own block comes first, then the rule that its old text occurs
    exactly once, then (for a Python file, when asked) whether the mutant would
    crash where its seed runs.
    """
    if site.blocked:
        return site.blocked
    if occurrences != 1:
        return f"{path} has {occurrences} occurrences of the site text, not one"
    if hazard and path.endswith(".py"):
        return mutant_hazard(text, text.replace(site.old, site.new))
    return None


def site_targets(
    defect: Defect,
    entries: Sequence[tuple[str, str, TableSite]],
    *,
    text_fields: Sequence[str],
    line_of: Callable[[str, TableSite], int] = changed_line,
    names: Callable[[str, str, TableSite, int], Sequence[str]] | None = None,
    places: Callable[[TableSite], Sequence[tuple]] | None = None,
    hazard: bool = False,
) -> tuple[Target, ...]:
    """One target per `(path, text, site)` entry, labelled with the file and line of its site.

    `line_of` says which seed line the site changes, `names` and `places` say
    where else a correct report may point, and `hazard` also refuses a Python
    mutant that would not run.
    """
    line_numbers = [line_of(text, site) for _, text, site in entries]
    ids = finding_ids(defect.name, [path for path, _, _ in entries], line_numbers)
    keywords = tuple(defect.keywords.split("|"))
    occurrences = [text.count(site.old) for _, text, site in entries]
    blocked_reasons = [
        _blocked_reason(path, text, site, found, hazard)
        for (path, text, site), found in zip(entries, occurrences, strict=True)
    ]
    return tuple(
        make_target(
            f"{defect.summary} at {path} line {line}",
            (ExactReplace(path, site.old, site.new),),
            blocked=reason,
            finding_id=finding_id,
            keywords=keywords,
            severities=defect.severities,
            text_fields=text_fields,
            provenance=defect.provenance,
            names=names(path, text, site, line) if names else (),
            places=places(site) if places else (),
        )
        for (path, text, site), line, finding_id, reason in zip(
            entries, line_numbers, ids, blocked_reasons, strict=True
        )
    )
