#!/usr/bin/env python3
"""Print the Checklist coverage rows of the contract-testing report.

    checklist_coverage.py --protocol <protocol> --role <role> [--role <role>]
        --tests <tests.json> [--skipped-type <test type>]...
        [--checklist <checklist.md>] [--profile <profile.md>]

`--tests` names a JSON list of `{"test": <test name>, "items": [<item name>]}`
that the skill writes after it writes the tests. The script reads the checklist
through `checklist_parser` and prints one row for each applicable item. The
profile (default: the file of the protocol, when one exists) maps each test
type to its items, so a skipped test type marks its items not applicable.

The script never reads or sets a test status, so a gap cannot change the result
that `contract_report.py` computes. It exits 0 when it prints rows. It exits 1
and prints the error on stderr when the checklist, the profile, or the input
is damaged, so a damaged input never shrinks the table.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from checklist_parser import (
    DEFAULT_CHECKLIST,
    ChecklistError,
    Item,
    is_separator_row,
    load_checklist,
    split_cells,
)

CORE = "Core"
ROLES = ("consumer", "provider")
COVERED = "covered"
NOT_APPLICABLE = "not applicable"
GAP = "gap"
#: The row order: gaps first, then covered rows, then not applicable rows.
VALUE_ORDER = (GAP, COVERED, NOT_APPLICABLE)
ROLE_NOT_SELECTED = "role not selected"
SKIPPED_BY_USER = "skipped by user"
#: The profile value of a core item that no test type covers.
NO_GENERATED_TEST = "no generated test"
PROFILES_DIR = Path(__file__).resolve().parents[1] / "references" / "profiles"

_LINK_TEXT = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_SECTION_END = re.compile(r"^## ", re.MULTILINE)


@dataclass(frozen=True)
class Row:
    id: str
    item: str
    kind: str
    detail: str
    evidence: str

    @property
    def value(self) -> str:
        return f"{self.kind} ({self.detail})" if self.detail else self.kind


def profile_items(text: str) -> dict[str, set[str]]:
    """The item names of each test type in a protocol profile.

    The `Test types` table lists the items of its protocol as links. The
    `Core checklist items` table maps each core item to one test type. Raises
    ValueError when a table is missing, so a damaged profile is never read as
    one that maps no item.
    """
    mapping: dict[str, set[str]] = {}
    for row in _table(text, "Test types", ("test type", "checklist items")):
        links = _LINK_TEXT.findall(row["checklist items"])
        mapping.setdefault(row["test type"], set()).update(links)
    for row in _table(text, "Core checklist items", ("core item", "test type")):
        if row["test type"] != NO_GENERATED_TEST:
            mapping.setdefault(row["test type"], set()).add(row["core item"])
    return mapping


def _section_body(text: str, heading: str) -> str:
    """The text under `## heading`, up to the next `## ` heading. Raises
    `ValueError` for a missing section."""
    start = re.search(rf"^## {re.escape(heading)}$", text, re.MULTILINE)
    if not start:
        raise ValueError(f"profile has no '{heading}' section")
    body = text[start.end() :]
    if end := _SECTION_END.search(body):
        body = body[: end.start()]
    return body


def _table(text: str, heading: str, required: tuple[str, ...]) -> list[dict[str, str]]:
    """The rows of the table under `## heading`, by lower-case column name.
    Raises `ValueError` for a missing section, a missing required column, a
    second line that is not a separator row, or a row of the wrong width."""
    lines = [
        line.strip()
        for line in _section_body(text, heading).splitlines()
        if line.lstrip().startswith("|")
    ]
    if len(lines) < 3:
        raise ValueError(f"profile section '{heading}' has no table rows")
    header = [cell.lower() for cell in split_cells(lines[0])]
    if missing := [column for column in required if column not in header]:
        raise ValueError(f"profile section '{heading}' has no column {missing}")
    if not is_separator_row(lines[1]):
        raise ValueError(f"profile section '{heading}': no separator row")
    rows = []
    for line in lines[2:]:
        cells = split_cells(line)
        if len(cells) != len(header):
            raise ValueError(f"profile section '{heading}': bad row {line!r}")
        rows.append(dict(zip(header, cells, strict=True)))
    return rows


def coverage_rows(
    items: list[Item],
    tests: object,
    protocol: str,
    roles: list[str],
    skipped_items: set[str],
) -> list[Row]:
    scope = [
        item
        for item in items
        if item.section == CORE or item.section.lower() == protocol.lower()
    ]
    tests_by_item: dict[str, list[str]] = {}
    for test in _checked(tests):
        for name in test["items"]:
            tests_by_item.setdefault(name, []).append(test["test"])
    unknown = sorted(set(tests_by_item) - {item.name for item in scope})
    if unknown:
        raise ValueError(f"tests name items outside the checklist scope: {unknown}")
    positions = _positions(items)
    rows = [
        _row(item, positions[item], tests_by_item, roles, skipped_items)
        for item in scope
    ]
    return sorted(rows, key=lambda row: VALUE_ORDER.index(row.kind))


def _checked(tests: object) -> list[dict[str, Any]]:
    """`tests` when it is a list of `{"test": <name>, "items": [<name>]}`."""
    valid = isinstance(tests, list) and all(
        isinstance(test, dict)
        and isinstance(test.get("test"), str)
        and isinstance(test.get("items"), list)
        and all(isinstance(name, str) for name in test["items"])
        for test in tests
    )
    if not valid:
        raise ValueError(
            'tests file must be a list of {"test": <name>, "items": [<name>]}'
        )
    return tests  # type: ignore[return-value]


def _positions(items: list[Item]) -> dict[Item, int]:
    """The 1-based position of each item among the items of its section."""
    seen: dict[str, int] = {}
    positions = {}
    for item in items:
        seen[item.section] = seen.get(item.section, 0) + 1
        positions[item] = seen[item.section]
    return positions


def _row(
    item: Item,
    position: int,
    tests_by_item: dict[str, list[str]],
    roles: list[str],
    skipped_items: set[str],
) -> Row:
    label = f"{item.name} ({', '.join(item.ids)})" if item.ids else item.name
    row_id = f"{item.section.lower()}-{position:02d}"
    if names := tests_by_item.get(item.name):
        return Row(row_id, label, COVERED, ", ".join(names), item.evidence)
    if item.side != "both" and item.side not in roles:
        return Row(row_id, label, NOT_APPLICABLE, ROLE_NOT_SELECTED, item.evidence)
    if item.name in skipped_items:
        return Row(row_id, label, NOT_APPLICABLE, SKIPPED_BY_USER, item.evidence)
    action = f"Action: add a test or pipeline check that shows: {item.evidence}"
    return Row(row_id, label, GAP, "", action)


def render(rows: list[Row]) -> str:
    counts = {kind: sum(row.kind == kind for row in rows) for kind in VALUE_ORDER}
    lines = [
        (
            f"Checklist coverage: covered {counts[COVERED]}, "
            f"not applicable {counts[NOT_APPLICABLE]}, gap {counts[GAP]}"
        ),
        "| ID | Item | Value | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    lines += [f"| {r.id} | {r.item} | {r.value} | {r.evidence} |" for r in rows]
    return "\n".join(lines) + "\n"


def _skipped_items(
    skipped_types: list[str], profile: Path | None, protocol: str
) -> set[str]:
    if not skipped_types:
        return set()
    path = profile or PROFILES_DIR / f"{protocol}.md"
    mapping = profile_items(path.read_text(encoding="utf-8"))
    unknown = sorted(set(skipped_types) - set(mapping))
    if unknown:
        raise ValueError(f"skipped test types not in the profile: {unknown}")
    return set().union(*(mapping[name] for name in skipped_types))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
    parser.add_argument("--protocol", required=True)
    parser.add_argument("--role", action="append", choices=ROLES, required=True)
    parser.add_argument("--tests", type=Path, required=True)
    parser.add_argument("--skipped-type", action="append", default=[])
    parser.add_argument("--checklist", type=Path, default=DEFAULT_CHECKLIST)
    parser.add_argument("--profile", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        items = load_checklist(args.checklist)
        tests = json.loads(args.tests.read_text(encoding="utf-8"))
        skipped = _skipped_items(args.skipped_type, args.profile, args.protocol)
        rows = coverage_rows(items, tests, args.protocol, args.role, skipped)
    except (ChecklistError, ValueError, OSError) as error:
        print(f"checklist_coverage: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(render(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
