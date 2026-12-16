#!/usr/bin/env python3
"""Select the knowledge cards that apply to a change (#2664).

Given changed file paths, return the cards under ``knowledge/cards/`` whose
``Scope:`` matches, grouped by partition, with a token estimate for each card
and for the whole selection. A partition reviewer's prompt carries only the
cards this script selects for its partition.

Selection rules match dev-team's ``select_lenses.py``, so ``/vet`` and
dev-team's ``/code-review`` cover the same lenses for the same change. vet is
installed on its own and cannot import dev-team, so the rules are ported here;
a repo test pins the two resolvers to the same answer on recorded diffs.

- ``Scope: always``: every non-empty change. The one exception is a lens in
  ``NON_EXECUTABLE_SKIP_ELIGIBLE`` when every changed file is non-executable.
- ``Scope:`` with a glob bullet block: any changed file ends with a glob's
  suffix, or equals a non-glob pattern by path or basename.
- ``Scope: added-only``: as a glob block, against added files only. With no
  added-file list, it matches like a glob block and warns.
- ``Scope: test-files``: any changed file is a test file.
- ``Scope: on-demand``: never.

Output (stdout, exit 0)::

    {"cards": [{"lens", "path", "partition", "tokens"}],
     "totalTokens": int,
     "partitionTokens": {"changed-code": int, "system": int},
     "warnings": [str]}

With ``--group-budget N`` the output also has ``"groups": {partition:
[[lens, ...], ...]}``: each partition's selected cards split into reviewer
groups of at most N tokens (``group_cards``), so ``/vet`` can dispatch one
reviewer per group instead of one per partition (#2715).

Exit 2 when the cards directory or a card cannot be read or lacks its
``Lens:``, ``Scope:`` or ``Context needs:`` line.

Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CARDS_DIR = PLUGIN_ROOT / "knowledge" / "cards"

#: Token budgets (provisional: #2664 AC 1's baseline was not run first).
#: A card may not exceed CARD_BUDGET; the cards selected for one partition
#: reviewer may not exceed PARTITION_BUDGET.
CARD_BUDGET = 2_500
PARTITION_BUDGET = 13_000

CHANGED_CODE = "changed-code"
SYSTEM = "system"
PARTITIONS = (CHANGED_CODE, SYSTEM)
#: Partition for each ``Context needs`` value: reviewers split by the context
#: they need, not by expertise.
PARTITION_BY_CONTEXT = {
    "diff-only": CHANGED_CODE,
    "full-file": CHANGED_CODE,
    "project-structure": SYSTEM,
}

SCOPE_ALWAYS = "always"
SCOPE_ON_DEMAND = "on-demand"
SCOPE_TEST_FILES = "test-files"
SCOPE_ADDED_ONLY = "added-only"

_SCOPE_RE = re.compile(r"^\s*Scope\s*:\s*(.*)$")
_LENS_RE = re.compile(r"^\s*Lens\s*:\s*(\S+)\s*$")
_CONTEXT_RE = re.compile(r"^\s*Context needs\s*:\s*(\S+)\s*$")
_BULLET_RE = re.compile(r"^\s*-\s*(\S+)")
_EXT_TOKEN_RE = re.compile(r"`?(\.\w[\w.]*)`?")

# --- ported from dev-team; a repo test pins these to the originals ---------
NON_EXECUTABLE_SKIP_ELIGIBLE = frozenset({"correctness-review"})
NON_EXECUTABLE_EXTENSIONS = frozenset(
    {
        ".md", ".mdx", ".rst", ".txt", ".json", ".toml", ".ini", ".cfg",
        ".svg", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf",
        ".lock",
    }
)  # fmt: skip
NON_EXECUTABLE_BASENAMES = frozenset(
    {
        "LICENSE", "LICENSE.txt", ".gitignore", ".editorconfig",
        ".gitattributes", "pnpm-lock.yaml",
    }
)  # fmt: skip
FUNCTIONAL_CONFIG_NAMES = frozenset({"claude.md", "agents.md"})
FUNCTIONAL_CONFIG_SEGMENTS = frozenset(
    {".claude", "agents", "skills", "prompts", "knowledge", "templates"}
)
_JS_TS_TEST_RE = re.compile(r"\.(test|spec)\.[^./]+$", re.IGNORECASE)
_STEP_DEF_RE = re.compile(r"(\.steps\.[^./]+$|StepDefinitions\.[^./]+$|Steps\.[^./]+$)")
_PYTHON_TEST_RE = re.compile(r"^(test_.+|.+_test)\.py$", re.IGNORECASE)
_CSHARP_MARKER_RE = re.compile(r"\[(Fact|Theory|Test|TestCase|TestMethod|TestClass)\]")
_JAVA_MARKER_RE = re.compile(r"@(Test|ParameterizedTest|TestFactory)\b")
_JAVA_CLASS_SUFFIXES = ("Test", "Tests", "TestCase", "Spec")
_PROBE_BYTES = 256 * 1024
# ---------------------------------------------------------------------------


class CardError(Exception):
    """A card or the cards directory cannot be used."""


@dataclass(frozen=True)
class Card:
    lens: str
    path: Path
    scope: object  # "always" | "on-demand" | "test-files" | list | (added-only, list)
    partition: str
    tokens: int


def estimate_tokens(text: str) -> int:
    """UTF-8 bytes / 4: the heuristic ``scripts/measure_tokens.py`` falls back to."""
    return len(text.encode("utf-8")) // 4


def parse_scope(lines: list[str]):
    """The first ``Scope:`` declaration, in dev-team's agent ``Scope:`` grammar."""
    for i, line in enumerate(lines):
        m = _SCOPE_RE.match(line)
        if not m:
            continue
        value = m.group(1).strip()
        lowered = value.lower()
        if lowered in (SCOPE_ALWAYS, SCOPE_ON_DEMAND, SCOPE_TEST_FILES):
            return lowered
        if lowered == SCOPE_ADDED_ONLY:
            globs = _bullets(lines, i)
            return (SCOPE_ADDED_ONLY, globs) if globs else None
        if value:
            return [f"**/*{t}" for t in _EXT_TOKEN_RE.findall(value)] or None
        return _bullets(lines, i) or None
    return None


def _bullets(lines: list[str], start: int) -> list[str]:
    globs = []
    for nxt in lines[start + 1 :]:
        b = _BULLET_RE.match(nxt)
        if not b:
            break
        globs.append(b.group(1).strip("`"))
    return globs


def _first(regex: re.Pattern, lines: list[str]) -> str | None:
    for line in lines:
        m = regex.match(line)
        if m:
            return m.group(1)
    return None


def parse_card(path: Path) -> Card:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CardError(f"unreadable card: {path}: {exc}") from exc
    lines = text.splitlines()
    lens = _first(_LENS_RE, lines)
    scope = parse_scope(lines)
    context = _first(_CONTEXT_RE, lines)
    if not lens or scope is None or context not in PARTITION_BY_CONTEXT:
        raise CardError(f"card lacks Lens:, Scope: or a known Context needs: {path}")
    return Card(lens, path, scope, PARTITION_BY_CONTEXT[context], estimate_tokens(text))


def load_cards(cards_dir: Path) -> list[Card]:
    if not cards_dir.is_dir():
        raise CardError(f"cards directory not found: {cards_dir}")
    return [parse_card(p) for p in sorted(cards_dir.glob("*.md"))]


def is_functional_config(file_path: str) -> bool:
    path = PurePosixPath(file_path)
    if path.name.lower() in FUNCTIONAL_CONFIG_NAMES:
        return True
    return any(seg in FUNCTIONAL_CONFIG_SEGMENTS for seg in path.parts)


def is_non_executable(file_path: str) -> bool:
    if is_functional_config(file_path):
        return False
    name = PurePosixPath(file_path).name
    if name in NON_EXECUTABLE_BASENAMES:
        return True
    return PurePosixPath(file_path).suffix.lower() in NON_EXECUTABLE_EXTENSIONS


def _probe(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            return fh.read(_PROBE_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


def is_test_file(file_path: str, root: Path) -> bool:
    """Name rules first; C# and Java also by content. An unreadable C# or Java
    file counts as a possible test, so a lens is never dropped by a failed read."""
    p = PurePosixPath(file_path)
    name, posix = p.name, p.as_posix()
    if name.lower().endswith(".feature") or _STEP_DEF_RE.search(name):
        return True
    if _JS_TS_TEST_RE.search(name):
        return True
    if "/__tests__/" in posix or posix.startswith("__tests__/"):
        return True
    if _PYTHON_TEST_RE.match(name):
        return True
    suffix = p.suffix.lower()
    if suffix == ".java" and p.stem.endswith(_JAVA_CLASS_SUFFIXES):
        return True
    if suffix in (".cs", ".java"):
        probe = _probe(root / file_path)
        marker = _CSHARP_MARKER_RE if suffix == ".cs" else _JAVA_MARKER_RE
        return not probe or bool(marker.search(probe))
    return False


def _matches(file_path: str, pattern: str) -> bool:
    if "*" in pattern:
        suffix = pattern.rsplit("*", 1)[-1]
        return bool(suffix) and file_path.endswith(suffix)
    return file_path == pattern or PurePosixPath(file_path).name == pattern


def _any_match(globs, files) -> bool:
    return any(_matches(f, g) for f in files for g in globs)


def card_applies(card: Card, changed, added, tests) -> tuple[bool, str | None]:
    """Whether ``card`` applies, and a warning to record when it does."""
    scope = card.scope
    if scope == SCOPE_ALWAYS:
        if card.lens in NON_EXECUTABLE_SKIP_ELIGIBLE and all(
            is_non_executable(f) for f in changed
        ):
            return False, f"skipped-non-executable:{card.lens}"
        return True, None
    if scope == SCOPE_ON_DEMAND:
        return False, None
    if scope == SCOPE_TEST_FILES:
        return any(f in tests for f in changed), None
    if isinstance(scope, tuple):
        eligible = changed if added is None else [f for f in changed if f in added]
        if not _any_match(scope[1], eligible):
            return False, None
        return True, (f"unnarrowed-added-only:{card.lens}" if added is None else None)
    return _any_match(scope, changed), None


def select(cards, changed, added=None, root: Path | None = None, partition=None):
    """Pure apart from the C#/Java test-file probe under ``root``."""
    base = root or Path.cwd()
    selected: list[Card] = []
    warnings: list[str] = []
    if changed:
        tests = {f for f in changed if is_test_file(f, base)}
        for card in cards:
            if partition and card.partition != partition:
                continue
            applies, warning = card_applies(card, changed, added, tests)
            if warning:
                warnings.append(warning)
            if applies:
                selected.append(card)
    selected.sort(key=lambda c: (PARTITIONS.index(c.partition), c.lens))
    by_partition = {p: 0 for p in PARTITIONS}
    for card in selected:
        by_partition[card.partition] += card.tokens
    warnings += [
        f"over-budget:{p}:{t}>{PARTITION_BUDGET}"
        for p, t in by_partition.items()
        if t > PARTITION_BUDGET
    ]
    return {
        "cards": [
            {
                "lens": c.lens,
                "path": _display_path(c.path),
                "partition": c.partition,
                "tokens": c.tokens,
            }
            for c in selected
        ],
        "totalTokens": sum(by_partition.values()),
        "partitionTokens": by_partition,
        "warnings": warnings,
    }


def group_cards(cards, budget: int) -> list[list]:
    """Split one partition's cards, in order, into groups of at most `budget`
    tokens. A card larger than `budget` gets a group of its own."""
    groups: list[list] = []
    total = 0
    for card in cards:
        if groups and total + card.tokens <= budget:
            groups[-1].append(card)
            total += card.tokens
        else:
            groups.append([card])
            total = card.tokens
    return groups


def selected_groups(cards, selection: dict, budget: int) -> dict[str, list[list]]:
    """`selection`'s cards (from `select`) as `group_cards` groups, by
    partition. A partition with no selected card has no group."""
    by_lens = {c.lens: c for c in cards}
    groups = {}
    for partition in PARTITIONS:
        chosen = [
            by_lens[c["lens"]]
            for c in selection["cards"]
            if c["partition"] == partition
        ]
        if chosen:
            groups[partition] = group_cards(chosen, budget)
    return groups


def _display_path(path: Path) -> str:
    """Plugin-relative when the card ships with vet, else the path as given."""
    resolved = path.resolve()
    if resolved.is_relative_to(PLUGIN_ROOT):
        return resolved.relative_to(PLUGIN_ROOT).as_posix()
    return str(path)


def _read_list(path: str) -> list[str]:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip()]


def read_change(args: argparse.Namespace) -> tuple[list[str], set[str] | None]:
    """Changed paths and added paths (None when no added list was given) from
    the shared ``--files``/``--files-from``/``--added``/``--added-from`` flags."""
    changed = list(args.files) + (
        _read_list(args.files_from) if args.files_from else []
    )
    added = None
    if args.added is not None or args.added_from:
        added = set(args.added or []) | set(
            _read_list(args.added_from) if args.added_from else []
        )
    return changed, added


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Select vet knowledge cards.")
    parser.add_argument("--files", nargs="*", default=[], help="changed paths")
    parser.add_argument(
        "--files-from", help="newline-separated changed paths ('-' = stdin)"
    )
    parser.add_argument("--added", nargs="*", default=None, help="newly added paths")
    parser.add_argument(
        "--added-from", help="newline-separated added paths ('-' = stdin)"
    )
    parser.add_argument("--partition", choices=PARTITIONS, help="only this partition")
    parser.add_argument("--cards-dir", type=Path, default=DEFAULT_CARDS_DIR)
    parser.add_argument("--root", type=Path, help="repository root for content probes")
    parser.add_argument(
        "--group-budget", type=int, help="also split each partition into groups"
    )
    args = parser.parse_args(argv)
    if args.group_budget is not None and args.group_budget < 1:
        parser.error("--group-budget must be at least 1")
    try:
        changed, added = read_change(args)
        cards = load_cards(args.cards_dir)
    except (OSError, CardError) as exc:
        print(f"select_cards: {exc}", file=sys.stderr)
        return 2
    result = select(cards, changed, added, args.root, args.partition)
    if args.group_budget is not None:
        result["groups"] = {
            partition: [[c.lens for c in group] for group in groups]
            for partition, groups in selected_groups(
                cards, result, args.group_budget
            ).items()
        }
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
