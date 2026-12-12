"""plugins/dev-team/scripts/lib/tier_signals/change_signals.py — change-based signals.

Each signal reads evidence that `escalate_tier.py collect` saved in the
evidence directory. A missing or unreadable file means the signal does not fire.
"""

from __future__ import annotations

from tier_signals import contract

# Thresholds measured with:
#   git log origin/main --no-merges --since=90.days --numstat
# over 198 merged commits (2026-12-12):
#   files per commit, p50/p75/p90/p95 = 10/20/53/108
#   lines (added + deleted) per commit, p50/p75/p90/p95 = 680/2742/8431/13166
# Both are set near p90, so "large" means the top decile of merged changes.
FILES_N = 50
LINES_N = 8000

NUMSTAT_FILE = "numstat.txt"  # keep in sync with escalate_tier.NUMSTAT_FILE
LARGE_CHANGE_ID = "large-change"


def parse_numstat(text: str) -> tuple[int, int] | None:
    """Return `(files, lines)` from `git diff --numstat` text, or None when a row is unparseable.

    One row is one file, so a rename (`old => new`) counts once. Lines are added
    plus deleted. A binary row (`-\\t-\\tpath`) counts as a file with no lines.
    """
    files = 0
    lines = 0
    for row in text.splitlines():
        if not row.strip():
            continue
        parts = row.split("\t", 2)
        if len(parts) != 3 or not parts[2].strip():
            return None
        added, deleted, _path = parts
        if added == deleted == "-":
            files += 1
            continue
        if not (added.isdigit() and deleted.isdigit()):
            return None
        files += 1
        lines += int(added) + int(deleted)
    return files, lines


def large_change(ctx: contract.Ctx) -> contract.Result | None:
    if ctx.dispatch_kind != contract.DISPATCH_REVIEW:
        return None
    try:
        text = (ctx.evidence_dir / NUMSTAT_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    totals = parse_numstat(text)
    if totals is None:
        return None
    files, lines = totals
    if files <= FILES_N and lines <= LINES_N:
        return None
    return contract.Result(
        id=LARGE_CHANGE_ID,
        kind=contract.KIND_STEP,
        base=contract.BASE_START,
        tier=None,
        evidence=f"{files} files (limit {FILES_N}), {lines} lines (limit {LINES_N})",
    )


SIGNALS = [large_change]
