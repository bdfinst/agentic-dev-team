"""Fetch a GitHub issue body for /refine-spec.

Holds the one definition of what an `owner/repo#n` issue reference is, so
the classifier and the fetcher accept and refuse the same references.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_ISSUE_REF = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+)#([1-9][0-9]*)")
_DOT_NAMES = (".", "..")


@dataclass(frozen=True)
class IssueRef:
    owner: str
    repo: str
    number: str

    @property
    def label(self) -> str:
        return f"{self.owner}/{self.repo}#{self.number}"


def parse_issue_ref(text: str) -> IssueRef | None:
    """Parse `owner/repo#n`; None when it is not a safe issue reference."""
    match = _ISSUE_REF.fullmatch(text)
    if match is None or match.group(2) in _DOT_NAMES:
        return None
    return IssueRef(*match.groups())
