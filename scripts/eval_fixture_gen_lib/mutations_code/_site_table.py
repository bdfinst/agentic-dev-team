"""The data a site table parses into: the places to plant a defect, grouped per seed."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TableSite:
    """One place to plant a defect: `old` becomes `new`, or the site is `blocked`."""

    old: str
    new: str
    blocked: str | None = None


@dataclass
class SeedSpec:
    """One seed's fixture files and its site tables, keyed by mutation kind."""

    stem: str
    code: str
    readme: str | None
    sites: dict[str, list[TableSite]] = field(default_factory=dict)
    rename: tuple[str, str, str] | None = None
    reword: TableSite | None = None
