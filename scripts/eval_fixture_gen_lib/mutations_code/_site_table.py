"""Site tables: the places to plant a defect, grouped per seed, and the one parser that reads them.

A table is `##` seed lines, `@` site lines, `- `/`+ ` block lines and `!` blocked-site
reasons. A problem in a row never stops the parse: every problem is collected and
raised once, naming the family and each row's number and text. Row 1 is the first
line after the leading blank lines.
"""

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


class RowProblems:
    """What is wrong with a site table's rows, raised together as one `ValueError`."""

    def __init__(self, family: str) -> None:
        self.family = family
        self._found: list[tuple[int, str, str]] = []

    def add(self, number: int, row: str, problem: str) -> None:
        self._found.append((number, row, problem))

    def raise_if_any(self) -> None:
        if not self._found:
            return
        lines = [f"{self.family} site table has {len(self._found)} bad row(s):"]
        lines += [
            f"  row {number}: {problem}: {row!r}"
            for number, row, problem in self._found
        ]
        raise ValueError("\n".join(lines))


def table_rows(table: str) -> list[tuple[int, str]]:
    """The rows of a table with their 1-based numbers."""
    return list(enumerate(table.strip("\n").split("\n"), start=1))


def is_block_line(line: str) -> bool:
    """A `- ` or `+ ` line of a block, or a bare `-` or `+` for a blank line."""
    return line.startswith(("- ", "+ ")) or line in {"-", "+"}


STRAY_SITE = "a site comes before any `##` seed line"
UNREADABLE = "unreadable site-table line"


def parse_table(
    table: str, *, arrow: str, with_readme: bool, family: str
) -> list[SeedSpec]:
    """Read a site table that names one file per seed.

    `arrow` separates the old and new text of a one-line site; a trailing arrow with
    nothing after it deletes the text. A `##` line holds a stem and a code file, and a
    README file too when `with_readme`.
    """
    seeds: list[SeedSpec] = []
    seed: SeedSpec | None = None
    entry: dict | None = None
    once: set[str] = set()
    problems = RowProblems(family)

    def close() -> None:
        nonlocal entry
        if entry is None:
            return
        old, new = "\n".join(entry["old"]), "\n".join(entry["new"])
        if entry["whole_lines"]:
            old, new = old + "\n", (new + "\n" if entry["new"] else "")
        site = TableSite(old, new, entry["blocked"])
        if entry["kind"] == "reword":
            seed.reword = site
        else:
            seed.sites.setdefault(entry["kind"], []).append(site)
        entry = None

    for number, line in table_rows(table):
        if line.startswith("## "):
            close()
            fields = line[3:].split()
            if len(fields) in ((2, 3) if with_readme else (2,)):
                seed = SeedSpec(
                    fields[0], fields[1], fields[2] if len(fields) == 3 else None
                )
                seeds.append(seed)
                once = set()
            else:
                shape = (
                    "stem, code file and optional README"
                    if with_readme
                    else "stem and code file"
                )
                problems.add(number, line, f"a `##` line holds a {shape}")
                seed = SeedSpec("", "", None)
                once = set()
        elif line.startswith("@ "):
            close()
            if seed is None:
                problems.add(number, line, STRAY_SITE)
                seed = SeedSpec("", "", None)
                once = set()
            kind, _, rest = line[2:].partition(" ")
            if kind in {"rename", "reword"}:
                if kind in once:
                    problems.add(number, line, f"a seed takes one `{kind}` row")
                once.add(kind)
            if kind == "rename":
                words = rest.split()
                if len(words) == 3:
                    seed.rename = tuple(words)  # type: ignore[assignment]
                else:
                    problems.add(
                        number,
                        line,
                        "a `rename` row holds a scope, an old name and a new name",
                    )
                continue
            old, found, new = rest.partition(arrow)
            if not found and rest.endswith(arrow.rstrip()):
                old, found = rest[: -len(arrow.rstrip())], arrow
            if rest and not found and rest != "[lines]":
                problems.add(
                    number,
                    line,
                    f"a one-line site holds old text, `{arrow.strip()}` and new text",
                )
            entry = {
                "kind": kind,
                "old": [old] if found else [],
                "new": [new] if found and new else [],
                "whole_lines": rest == "[lines]",
                "blocked": None,
            }
        elif entry is not None and is_block_line(line):
            entry["old" if line[0] == "-" else "new"].append(line[2:])
        elif entry is not None and line.startswith("! "):
            entry["blocked"] = line[2:]
        elif line.strip():
            problems.add(number, line, UNREADABLE)
    close()
    problems.raise_if_any()
    return seeds
