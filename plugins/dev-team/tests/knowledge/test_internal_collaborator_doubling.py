"""Structural checks for knowledge/internal-collaborator-doubling.md, the
single normative source for the internal-collaborator doubling rule.

The checks cover what programs read: the blocker table's shape, the
`double-waiver` marker syntax the internal-double detector parses, the files
the See-also section names, and that no other knowledge, agent, or skill file
restates the rule. Anchored headings other docs link to are resolved by
`scripts/check_md_references.py` (see tests/repo/test_md_reference.py).
"""

from __future__ import annotations

import re
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0, str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "test-design" / "scripts")
)

import internal_double_detector  # type: ignore[import-not-found]

DOC = (
    REPO_ROOT
    / "plugins"
    / "dev-team"
    / "knowledge"
    / "internal-collaborator-doubling.md"
)

TREE_ROOTS = ("knowledge", "agents", "skills")


@pytest.fixture(scope="module")
def text() -> str:
    return DOC.read_text(encoding="utf-8")


def test_doc_exists() -> None:
    assert DOC.is_file()


# --- Required sections ---


def test_blocker_table_has_three_rows_with_remedy(text: str) -> None:
    for blocker, keyword in (
        ("B1", "Out-of-process handle"),
        ("B2", "Ambient state"),
        ("B3", "Prohibitive real cost"),
    ):
        assert blocker in text
        assert keyword in text
    # Each row has a "Preferred remedy" — verify the column header exists
    # once, and three data rows follow it (one per blocker).
    assert "Preferred remedy before doubling" in text
    row_count = len(re.findall(r"\|\s*\*\*B[123]\*\*\s*\|", text))
    assert row_count == 3


def test_patching_never_admissible_content(text: str) -> None:
    assert "never" in text and "admissible" in text
    for term in ("patch", "spyOn", "monkeypatch"):
        assert term.lower() in text.lower()


def test_waiver_marker_present(
    text: str,
) -> None:
    blockers = set()
    for line in text.splitlines():
        if "double-waiver:" in line and line.lstrip().startswith(("//", "#")):
            waiver = internal_double_detector.find_waiver([line], 1)
            assert waiver is not None, line
            assert internal_double_detector.valid_blocker(waiver[0]), line
            blockers.add(waiver[0])
    assert blockers == {"B1", "B2", "B3"}


def test_cross_reference_present(text: str) -> None:
    assert "## See also" in text
    see_also = text.split("## See also", 1)[1]
    cited = set(re.findall(r"`([\w-]+\.md)`", see_also))
    assert {"test-doubles.md", "component-test-patterns.md"} <= cited
    for name in cited:
        assert (DOC.parent / name).is_file(), name


# --- Non-duplication (tree-wide) ---


def _iter_other_md_files():
    plugin_root = REPO_ROOT / "plugins" / "dev-team"
    for root_name in TREE_ROOTS:
        root = plugin_root / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*.md"):
            if path.resolve() == DOC.resolve():
                continue
            yield path


@pytest.mark.parametrize(
    "needle",
    [
        "Out-of-process handle",
        "Prohibitive real cost",
        "double-waiver: B",
        "It's an injected interface",
        "a collaborator declared in the project's own first-party source stays real",
    ],
)
def test_blocker_content_not_duplicated_elsewhere(needle: str) -> None:
    offenders = []
    for path in _iter_other_md_files():
        content = path.read_text(encoding="utf-8", errors="ignore")
        if needle in content:
            offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, (
        f"'{needle}' from internal-collaborator-doubling.md duplicated in: {offenders}"
    )
