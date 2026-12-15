#!/usr/bin/env python3
"""Build the vet plugin's knowledge cards from dev-team's review lenses (#2664).

Each in-scope dev-team lens (one that ``select_lenses.py`` can return) gets one
card under ``plugins/vet/knowledge/cards/<lens>.md``. A card carries the lens's
``Scope:`` declaration verbatim, its ``Context needs``, its severity rubric, and
its detection checklist. The dev-team agent file stays the single source of the
checklist; the card is derived from it, and ``--check`` fails when a card has
drifted from its source. Both review architectures therefore judge a change
against the same checklist, which is what makes their comparison fair.

Checklist items tagged ``[MECHANICAL] rule: <id>`` leave the card's checklist: a
linter enforces them, so the card names them under "Tool-checked rules" instead
(#2664 AC 6). Items tagged ``[MECHANICAL] no rule: ...`` stay, because no tool
covers them.

Repo-root dev tooling: it reads dev-team's tree and writes vet's. It never ships.

Usage:
    python3 scripts/vet_build_cards.py          # write the cards
    python3 scripts/vet_build_cards.py --check  # exit 1 when any card is stale
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_TEAM = REPO_ROOT / "plugins" / "dev-team"
VET_KNOWLEDGE = REPO_ROOT / "plugins" / "vet" / "knowledge"
CARDS_DIR = VET_KNOWLEDGE / "cards"
REFERENCE_DIR = VET_KNOWLEDGE / "reference"
GENERATED_DIRS = (CARDS_DIR, REFERENCE_DIR)
GITHUB_BLOB = "https://github.com/bdfinst/agentic-dev-team/blob/main/"

sys.path.insert(0, str(DEV_TEAM / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import citation_lint
import select_lenses

#: Knowledge that vet's own ``knowledge/core.md`` replaces, so no card
#: references it and it is not copied.
CORE_REPLACES = frozenset(
    {
        "adversarial-review-protocol",
        "agent-review-methodology",
        "review-agent-output-contract",
    }
)
_KNOWLEDGE_REF_RE = re.compile(r"knowledge/([\w-]+)\.md")
_REL_LINK_RE = re.compile(r"\]\((?!https?://|#|mailto:)([^)\s]+)\)")

#: Section headings that hold a lens's detection checklist, first match wins.
CHECKLIST_HEADINGS = ("Detect", "Detection Patterns")
#: Section that holds a lens's severity rubric when it has no ``Severity:`` line.
SEVERITY_HEADING = "Severity Rules"

_HEADING_RE = re.compile(r"^## (.+?)\s*$")
_MECHANICAL_RULE_RE = re.compile(r"\s*\[MECHANICAL\] rule:\s*(\S+)\s*$")
_CONTEXT_RE = re.compile(r"^Context needs:\s*(.+?)\s*$")


def in_scope_lenses() -> list[str]:
    """Lenses the per-diff resolver can return: the roster minus on-demand."""
    roster, _ = select_lenses.build_review_roster(
        select_lenses.DEFAULT_AGENTS_DIR, select_lenses.DEFAULT_REGISTRY
    )
    return sorted(
        name for name, scope, _ in roster if scope != select_lenses.SCOPE_ON_DEMAND
    )


def _section(lines: list[str], heading: str) -> list[str] | None:
    """Body lines of the ``## <heading>`` section, or None when absent."""
    for i, line in enumerate(lines):
        m = _HEADING_RE.match(line)
        if m and m.group(1) == heading:
            body = []
            for nxt in lines[i + 1 :]:
                if _HEADING_RE.match(nxt):
                    break
                body.append(nxt)
            return body
    return None


def _scope_block(lines: list[str]) -> list[str]:
    """The first ``Scope:`` line plus its bullet block, verbatim."""
    for i, line in enumerate(lines):
        m = select_lenses._SCOPE_RE.match(line)
        if m:
            block = [line.strip()]
            value = m.group(1).strip().lower()
            if value in ("", select_lenses.SCOPE_ADDED_ONLY):
                for nxt in lines[i + 1 :]:
                    if not select_lenses._BULLET_RE.match(nxt):
                        break
                    block.append(nxt.rstrip())
            return block
    raise ValueError("no Scope: line")


def _severity(lines: list[str]) -> list[str]:
    """The ``Severity:`` paragraph, or the ``Severity Rules`` section body."""
    for i, line in enumerate(lines):
        if line.startswith("Severity:"):
            para = []
            for nxt in lines[i:]:
                if not nxt.strip():
                    break
                para.append(nxt.rstrip())
            return para
    section = _section(lines, SEVERITY_HEADING)
    return _trim(section) if section else []


def _context_needs(lines: list[str]) -> str:
    for line in lines:
        m = _CONTEXT_RE.match(line)
        if m:
            return m.group(1)
    raise ValueError("no Context needs: line")


def _trim(body: list[str]) -> list[str]:
    start, end = 0, len(body)
    while start < end and not body[start].strip():
        start += 1
    while end > start and not body[end - 1].strip():
        end -= 1
    return [line.rstrip() for line in body[start:end]]


def split_tool_checked(checklist: list[str]) -> tuple[list[str], list[str]]:
    """Move ``[MECHANICAL] rule: <id>`` items out of the checklist.

    Returns ``(kept_lines, rule_ids)``; rule ids are de-duplicated, in order.
    """
    kept: list[str] = []
    rules: list[str] = []
    for line in checklist:
        m = _MECHANICAL_RULE_RE.search(line)
        if m:
            if m.group(1) not in rules:
                rules.append(m.group(1))
            continue
        kept.append(line)
    return _drop_empty_groups(kept), rules


def _drop_empty_groups(lines: list[str]) -> list[str]:
    """Drop a ``Label:`` line left with no bullets, and collapse blank runs."""
    out: list[str] = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.endswith(":") and not stripped.startswith(("-", "#")):
            following = next((n for n in lines[i + 1 :] if n.strip()), "")
            if not following.lstrip().startswith("-"):
                continue
        if not stripped and (not out or not out[-1].strip()):
            continue
        out.append(line)
    return out


def cited_knowledge(agent_text: str) -> list[str]:
    """dev-team knowledge files a lens cites or links, minus the ones core replaces."""
    names = set(citation_lint.parse_cites(agent_text) or [])
    names |= set(_KNOWLEDGE_REF_RE.findall(agent_text))
    return sorted(
        n
        for n in names - CORE_REPLACES
        if (DEV_TEAM / "knowledge" / f"{n}.md").is_file()
    )


def render_reference(name: str) -> str:
    """A dev-team knowledge file, with relative links made absolute so they
    still resolve once the file ships inside vet."""
    source = DEV_TEAM / "knowledge" / f"{name}.md"
    text = source.read_text(encoding="utf-8")

    def absolute(m: re.Match) -> str:
        target, _, anchor = m.group(1).partition("#")
        resolved = (source.parent / target).resolve().relative_to(REPO_ROOT)
        return f"]({GITHUB_BLOB}{resolved.as_posix()}{'#' + anchor if anchor else ''})"

    header = (
        f"<!-- Copied by scripts/vet_build_cards.py from "
        f"plugins/dev-team/knowledge/{name}.md. Do not edit by hand. -->\n\n"
    )
    return header + _REL_LINK_RE.sub(absolute, text)


def render_index(names: list[str]) -> str:
    """Section summaries and anchors for the copied files, from dev-team's index."""
    index = json.loads((DEV_TEAM / "knowledge" / "index.json").read_text("utf-8"))
    subset = {
        f"{n}.md": index[f"plugins/dev-team/knowledge/{n}.md"]
        for n in names
        if f"plugins/dev-team/knowledge/{n}.md" in index
    }
    return json.dumps(subset, indent=2, sort_keys=True) + "\n"


def render_card(lens: str, agent_text: str) -> str:
    lines = agent_text.splitlines()
    checklist = next(
        (s for h in CHECKLIST_HEADINGS if (s := _section(lines, h)) is not None),
        None,
    )
    if checklist is None:
        raise ValueError(f"{lens}: no checklist section {CHECKLIST_HEADINGS}")
    kept, rules = split_tool_checked(_trim(checklist))
    out = [
        f"# {lens} card",
        "",
        (
            "<!-- Generated by scripts/vet_build_cards.py from "
            f"plugins/dev-team/agents/{lens}.md. Do not edit by hand. -->"
        ),
        "",
        f"Lens: {lens}",
        *_scope_block(lines),
        f"Context needs: {_context_needs(lines)}",
        f"References: {', '.join(cited_knowledge(agent_text)) or 'none'}",
        "",
    ]
    severity = _severity(lines)
    if severity:
        out += [*severity, ""]
    out += ["## Checklist", "", *_trim(kept), ""]
    if rules:
        out += [
            "## Tool-checked rules",
            "",
            (
                "These checks belong to ESLint. Do not re-report a violation that "
                "ESLint reports; judge only what the rule cannot see."
            ),
            "",
            *(f"- eslint `{r}`" for r in rules),
            "",
        ]
    return "\n".join(out)


def build_all() -> dict[Path, str]:
    """Every generated file: the cards, the copied references, and their index."""
    texts = {
        lens: (DEV_TEAM / "agents" / f"{lens}.md").read_text(encoding="utf-8")
        for lens in in_scope_lenses()
    }
    files = {
        CARDS_DIR / f"{lens}.md": render_card(lens, t) for lens, t in texts.items()
    }
    refs = sorted({n for t in texts.values() for n in cited_knowledge(t)})
    files |= {REFERENCE_DIR / f"{n}.md": render_reference(n) for n in refs}
    files[REFERENCE_DIR / "index.json"] = render_index(refs)
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail on stale cards")
    args = parser.parse_args(argv)
    wanted = build_all()
    existing = {p for d in GENERATED_DIRS if d.is_dir() for p in d.iterdir()}
    stale = sorted(
        str(p.relative_to(REPO_ROOT))
        for p, text in wanted.items()
        if not p.is_file() or p.read_text(encoding="utf-8") != text
    )
    extra = sorted(str(p.relative_to(REPO_ROOT)) for p in existing - set(wanted))
    if args.check:
        for path in stale:
            print(f"stale: {path}", file=sys.stderr)
        for path in extra:
            print(f"orphan: {path}", file=sys.stderr)
        if stale or extra:
            print("run: python3 scripts/vet_build_cards.py", file=sys.stderr)
            return 1
        return 0
    for d in GENERATED_DIRS:
        d.mkdir(parents=True, exist_ok=True)
    for path, text in wanted.items():
        path.write_text(text, encoding="utf-8")
    for path in extra:
        (REPO_ROOT / path).unlink()
    print(f"wrote {len(wanted)} files, removed {len(extra)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
