#!/usr/bin/env python3
"""Options-completeness check for the /code-review process doc.

The doc's ``## Options`` table must list every flag in SKILL.md's
``## Parse Arguments`` table and every review environment variable the skill's
markdown names, and the doc must name no flag or variable the skill lacks.
Run it in both directions so a flag added to the skill without a doc row, and
a doc row left behind after a flag is removed, both fail.

Exit 0 when the doc matches, 1 when it does not (one problem per line on
stdout), 2 when SKILL.md or the doc is missing.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import takewhile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SKILL_DIR = REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review"
DEFAULT_DOC = REPO_ROOT / "plugins" / "dev-team" / "docs" / "code-review-process.md"
FLAG_RE = re.compile(r"--[a-z][a-z0-9-]*")
ENV_VAR_RE = re.compile(r"\b(?:DEV_TEAM|PR_GATE)_[A-Z_]+")
OPTIONS_HEADER = ["option", "default", "use it when"]
HEADER_ROWS = 2  # the header row and the separator row under it
PLACEHOLDERS = {"-", "n/a", "tbd", "todo"}
MAX_USE_IT_WHEN_SENTENCES = 2
INLINE_CODE_RE = re.compile(r"`([^`]+)`")
INVOCATIONS = ("/code-review", "/review")  # the command and its alias
# Names the doc may mention that are not review options, each with the reason.
PROSE_ALLOWLIST = {
    "DEV_TEAM_TELEMETRY": (
        "named to say it does not gate the gate-bypass audit log; "
        "it is not a review option"
    ),
}
# A sentence ends at . ! or ? then whitespace then an uppercase letter, a
# backtick or an opening parenthesis, so "e.g. in CI" and "v1.2" do not split.
SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z`(])")


def _fenced_lines(text: str) -> Iterator[tuple[str, bool]]:
    """Each line with whether it is inside a fenced code block.

    The opening and closing fence lines count as inside.
    """
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            yield line, True
            in_fence = not in_fence
        else:
            yield line, in_fence


def _section(text: str, title: str) -> list[str]:
    """Lines under the ``## <title>`` heading, up to the next ``## `` heading.

    Headings inside fenced code blocks are ignored. Returns [] when absent.
    """
    lines: list[str] = []
    in_section = False
    for line, in_fence in _fenced_lines(text):
        if not in_fence and line.startswith("## "):
            in_section = line[3:].strip() == title
            continue
        if in_section:
            lines.append(line)
    return lines


def _split_cells(row: str) -> list[str]:
    """Split a markdown table row on pipes outside backtick spans.

    ``\\|`` never splits. The leading and trailing pipes are dropped.
    """
    cells: list[str] = []
    current: list[str] = []
    in_code = False
    i = 0
    body = row.strip()
    while i < len(body):
        char = body[i]
        if char == "\\" and body[i + 1 : i + 2] == "|":
            current.append("|")
            i += 2
            continue
        if char == "`":
            in_code = not in_code
        if char == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        i += 1
    cells.append("".join(current).strip())
    if body.startswith("|"):
        cells = cells[1:]
    if body.endswith("|"):
        cells = cells[:-1]
    return cells


def _first_cell(cells: list[str]) -> str:
    """The first cell, or "" for a row with no cells (a bare ``|``)."""
    return cells[0] if cells else ""


def skill_flags(skill_text: str) -> set[str]:
    """Flags named in the first column of SKILL.md's Parse Arguments table."""
    options: set[str] = set()
    for line in _section(skill_text, "Parse Arguments"):
        if _is_table_row(line):
            options.update(FLAG_RE.findall(_first_cell(_split_cells(line))))
    return options


def skill_env_vars(texts: list[str]) -> set[str]:
    """Review environment variables named in any of the skill's markdown."""
    return {name for text in texts for name in ENV_VAR_RE.findall(text)}


@dataclass(frozen=True)
class OptionRow:
    """One row of the doc's Options table."""

    label: str  # first cell, backticks removed
    names: list[str]  # flags and env vars named in the first cell
    cells: list[str]

    @property
    def malformed(self) -> bool:
        return len(self.cells) != len(OPTIONS_HEADER) or not self.names

    @property
    def default(self) -> str:
        return self.cells[1]

    @property
    def use_it_when(self) -> str:
        return self.cells[2]


def _is_table_row(line: str) -> bool:
    return line.lstrip().startswith("|")


def _header_index(lines: list[str]) -> int | None:
    """Index of the Options table header row, or None when there is none."""
    for index, line in enumerate(lines):
        if (
            _is_table_row(line)
            and [cell.lower() for cell in _split_cells(line)] == OPTIONS_HEADER
        ):
            return index
    return None


def _parse_rows(lines: list[str]) -> list[OptionRow]:
    """One OptionRow per table row, up to the first line that is not a row."""
    rows: list[OptionRow] = []
    for row in takewhile(_is_table_row, lines):
        cells = _split_cells(row)
        first = _first_cell(cells)
        rows.append(
            OptionRow(
                label=first.replace("`", ""),
                names=FLAG_RE.findall(first) + ENV_VAR_RE.findall(first),
                cells=cells,
            )
        )
    return rows


def doc_options(doc_text: str) -> list[OptionRow] | None:
    """Rows of the doc's ``## Options`` table, or None when it has none."""
    lines = _section(doc_text, "Options")
    header = _header_index(lines)
    if header is None:
        return None
    return _parse_rows(lines[header + HEADER_ROWS :])


def _coverage_problems(documented: set[str], skill_names: set[str]) -> list[str]:
    """`missing:` for skill names with no row, `stale:` for rows the skill lacks."""
    return [f"missing: {name}" for name in sorted(skill_names - documented)] + [
        f"stale: {name}" for name in sorted(documented - skill_names)
    ]


def _cell_problems(option_name: str, kind: str, cell: str) -> list[str]:
    """Blank or placeholder problem for one Default / Use-it-when cell."""
    if not cell:
        return [f"empty {kind}: {option_name}"]
    if cell.lower() in PLACEHOLDERS:
        return [f"placeholder {kind}: {option_name}"]
    return []


def _row_problems(rows: list[OptionRow]) -> list[str]:
    """Quality problems in each Options row, named by the row's first option."""
    problems: list[str] = []
    for row in rows:
        if row.malformed:
            problems.append(f"malformed row: {row.label}")
            continue
        name = row.names[0]
        problems += _cell_problems(name, "default", row.default)
        problems += _cell_problems(name, "use-it-when", row.use_it_when)
        if len(SENTENCE_BREAK_RE.split(row.use_it_when)) > MAX_USE_IT_WHEN_SENTENCES:
            problems.append(f"use-it-when too long: {name}")
    return problems


def _command_name(command: str) -> str:
    """The first whitespace-separated token of ``command``, or "" when blank."""
    return next(iter(command.split()), "")


def _invocation_flags(doc_text: str) -> list[str]:
    """Flags in code spans or fenced lines that start with a review command."""
    commands: list[str] = []
    for line, in_fence in _fenced_lines(doc_text):
        if in_fence:
            commands.append(line.strip())
        else:
            commands += INLINE_CODE_RE.findall(line)
    return [
        flag
        for command in commands
        if _command_name(command) in INVOCATIONS
        for flag in FLAG_RE.findall(command)
    ]


def _prose_problems(
    doc_text: str, skill_names: set[str], already_stale: set[str]
) -> list[str]:
    """`stale-prose:` for flags and env vars the doc names that the skill lacks."""
    mentioned = _invocation_flags(doc_text) + [
        name for name in ENV_VAR_RE.findall(doc_text) if name not in PROSE_ALLOWLIST
    ]
    known = skill_names | already_stale
    return [
        f"stale-prose: {name}"
        for name in dict.fromkeys(mentioned)  # first-seen order, no repeats
        if name not in known
    ]


def check(skill_text: str, skill_markdown_texts: list[str], doc_text: str) -> list[str]:
    """One-line problems between the skill's options and the doc's Options table.

    ``skill_markdown_texts`` is every markdown file of the skill, SKILL.md
    included; the env vars come from it alone.

    Every problem is reported, not only the first. A skill side that yields no
    flags or no env vars is itself a problem, so an unparsed SKILL.md cannot
    pass by matching an empty doc.
    """
    flags = skill_flags(skill_text)
    env_vars = skill_env_vars(skill_markdown_texts)
    skill_names = flags | env_vars
    problems = []
    if not flags:
        problems.append("no skill options table")
    if not env_vars:
        problems.append("no skill env vars")
    rows = doc_options(doc_text)
    if rows is None:
        problems.append("no options table")
        rows = []
    documented = {name for row in rows for name in row.names}
    return (
        problems
        + _coverage_problems(documented, skill_names)
        + _row_problems(rows)
        + _prose_problems(doc_text, skill_names, documented - skill_names)
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skill-dir", type=Path, default=DEFAULT_SKILL_DIR)
    parser.add_argument("--doc", type=Path, default=DEFAULT_DOC)
    args = parser.parse_args(argv)

    skill_path = args.skill_dir / "SKILL.md"
    absent = [path for path in (skill_path, args.doc) if not path.is_file()]
    for path in absent:
        print(f"error: file not found: {path}", file=sys.stderr)
    if absent:
        return 2

    skill_markdown_texts = [
        path.read_text(encoding="utf-8")
        for path in sorted(args.skill_dir.rglob("*.md"))
    ]
    problems = check(
        skill_path.read_text(encoding="utf-8"),
        skill_markdown_texts,
        args.doc.read_text(encoding="utf-8"),
    )
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
