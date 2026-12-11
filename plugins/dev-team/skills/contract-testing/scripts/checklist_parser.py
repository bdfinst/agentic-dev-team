#!/usr/bin/env python3
"""Parse knowledge/contract-test-checklist.md into checklist items.

    checklist_parser.py [<checklist.md>]

The checklist holds one table for each H2 section. Each row is one item. The
columns are `Name`, `Side` and `Evidence`, plus an optional `Requirements`
column of requirement IDs (for example `P-1, C-3`). `Side` is `consumer`,
`provider` or `both`. The prose syntax rules are in the checklist itself.

`parse_checklist` and `load_checklist` return one `Item` for each row. They
raise `ChecklistError`, naming the item, when a cell is empty, a side is
invalid, a name repeats, or a table has the wrong columns. They never skip a
malformed item, so a damaged checklist cannot pass as a smaller one.

With no argument the command prints the shipped checklist as JSON. It exits 1
and prints the error on stderr when the checklist is malformed.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

SIDES = ("consumer", "provider", "both")
REQUIRED_COLUMNS = ("name", "side", "evidence")
OPTIONAL_COLUMNS = ("requirements",)
REQUIREMENT_ID = re.compile(r"^[PCX]-\d+$")
DEFAULT_CHECKLIST = (
    Path(__file__).resolve().parents[3] / "knowledge" / "contract-test-checklist.md"
)

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_H2 = re.compile(r"^ {0,3}## +(.+?)(?: +#+)?\s*$")
_SEPARATOR_CELL = re.compile(r"^:?-+:?$")


class ChecklistError(ValueError):
    """The checklist holds an item or table that the parser cannot accept."""


@dataclass(frozen=True)
class Item:
    name: str
    side: str
    evidence: str
    section: str
    ids: tuple[str, ...] = ()


def parse_checklist(text: str) -> list[Item]:
    items: list[Item] = []
    seen: set[str] = set()
    for section, table in _tables(text):
        for item in _items(section, table):
            if item.name in seen:
                raise ChecklistError(f"item {item.name!r}: name appears twice")
            seen.add(item.name)
            items.append(item)
    if not items:
        raise ChecklistError("no checklist items found")
    return items


def load_checklist(path: Path = DEFAULT_CHECKLIST) -> list[Item]:
    return parse_checklist(Path(path).read_text(encoding="utf-8"))


def _tables(text: str):
    """Yield `(section, rows)` for each table outside a code fence.

    Raises ChecklistError for a table row or separator without a leading pipe,
    and for a code fence that never closes, because the parser would otherwise
    drop those items without a word.
    """
    section = ""
    fence = ""
    table: list[str] = []
    for line in [*text.splitlines(), ""]:
        if match := _FENCE.match(line):
            marker = match.group(1)
            if not fence:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = ""
        in_fence = bool(fence)
        if not in_fence and line.lstrip().startswith("|"):
            table.append(line.strip())
            continue
        if not in_fence and "|" in line and (table or is_separator_row(line)):
            raise ChecklistError(
                f"table line without a leading pipe in section {section!r}: "
                f"{line.strip()!r}"
            )
        if table:
            yield section, table
            table = []
        if not in_fence and (match := _H2.match(line)):
            section = match.group(1)
        elif not in_fence and line.startswith("# "):
            section = ""
    if fence:
        raise ChecklistError("code fence is never closed")


def is_separator_row(line: str) -> bool:
    cells = split_cells(line)
    return len(cells) > 1 and all(_SEPARATOR_CELL.match(cell) for cell in cells)


def split_cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def _items(section: str, table: list[str]):
    where = f"section {section!r}" if section else "a table before any H2 section"
    if len(table) < 2:
        raise ChecklistError(f"{where}: table has no header separator or rows")
    header = [cell.lower() for cell in split_cells(table[0])]
    allowed = REQUIRED_COLUMNS + OPTIONAL_COLUMNS
    missing = [col for col in REQUIRED_COLUMNS if col not in header]
    unknown = [col for col in header if col not in allowed]
    if missing or unknown or len(set(header)) != len(header):
        raise ChecklistError(
            f"{where}: columns must be Name, Side, Evidence and optionally "
            f"Requirements; got {split_cells(table[0])}"
        )
    separator = split_cells(table[1])
    if len(separator) != len(header) or not all(
        _SEPARATOR_CELL.match(cell) for cell in separator
    ):
        raise ChecklistError(f"{where}: second table line is not a separator row")
    if not section:
        raise ChecklistError(f"{where}: put each item table under an H2 heading")
    rows = table[2:]
    if not rows:
        raise ChecklistError(f"{where}: table has no items")
    for number, row in enumerate(rows, start=1):
        cells = split_cells(row)
        label = f"item {cells[0]!r}" if cells and cells[0] else f"row {number}"
        if len(cells) != len(header):
            raise ChecklistError(
                f"{label} in {where}: expected {len(header)} cells, got {len(cells)}"
            )
        fields = dict(zip(header, cells, strict=True))
        for column in header:
            if not fields[column]:
                raise ChecklistError(f"{label} in {where}: field {column!r} is empty")
        if fields["side"] not in SIDES:
            raise ChecklistError(
                f"{label} in {where}: side {fields['side']!r} is not one of "
                f"{', '.join(SIDES)}"
            )
        cell = fields.get("requirements", "")
        ids = tuple(part.strip() for part in cell.split(",")) if cell else ()
        for requirement in ids:
            if not REQUIREMENT_ID.match(requirement):
                raise ChecklistError(
                    f"{label} in {where}: {requirement!r} is not a requirement ID"
                )
        yield Item(
            name=fields["name"],
            side=fields["side"],
            evidence=fields["evidence"],
            section=section,
            ids=ids,
        )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else DEFAULT_CHECKLIST
    try:
        items = load_checklist(path)
    except (ChecklistError, OSError) as error:
        print(f"checklist_parser: {error}", file=sys.stderr)
        return 1
    print(json.dumps([asdict(item) for item in items], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
