"""plugins/dev-team/scripts/lib/tier_signals/change_signals.py — change-based signals.

Each signal reads evidence that `escalate_tier.py collect` saved in the
evidence directory. A missing or unreadable file means the signal does not fire.
`escalate_tier.py decide` checks every `*.json` file in the evidence directory
first (`check_evidence_dir`), so a malformed `risk.json` exits 2 before any
signal runs; the unparseable-file handling here covers direct calls only.

Three signals read a scope file's history. Each is one rule and fires on its
own:

- `churn`: a scope file's commit count is greater than
  `CHURN_COMMITS_THRESHOLD`. The count comes from `risk.json` (saved `get_risk`
  output) when that file exists, else from the git log of the last `WINDOW_DAYS`.
- `fix-churn`: a scope file has more than `FIX_COMMITS_THRESHOLD` fix commits
  (subject starts with `fix`) in the git log of the last `WINDOW_DAYS`.
- `owned-path`: a scope file matches a non-catch-all CODEOWNERS pattern.

`fix-churn` and `owned-path` read git and CODEOWNERS whether or not `risk.json`
exists; only the source of `churn`'s count depends on it.

`risk.json` has one of these shapes:

    {"src/a.py": {"churn": 9}, "src/b.py": 2}      path -> number or {"churn": n}
    [{"path": "src/a.py", "churn": 9}, ...]       list of entries
    {"files": <either shape above>}                wrapper object

An entry's count is its `churn` or `commits_90d` field: an int or float, not a
bool. Entries without a path or a numeric count are skipped. When the file
exists but is unreadable or no shape matches, `churn` does not fire and does not
read git.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import tier_ladder
from tier_signals import contract, path_patterns

# Thresholds measured with:
#   git log origin/main --no-merges --since=90.days --numstat
# over 198 merged commits (2026-12-12):
#   files per commit, p50/p75/p90/p95 = 10/20/53/108
#   lines (added + deleted) per commit, p50/p75/p90/p95 = 680/2742/8431/13166
# Both are set near p90, so "large" means the top decile of merged changes.
LARGE_CHANGE_FILES_THRESHOLD = 50
LARGE_CHANGE_LINES_THRESHOLD = 8000

LARGE_CHANGE_ID = "large-change"

# Per-file thresholds measured with:
#   git log origin/main --no-merges --since=90.days --format=@@%s --name-only
# over 9464 files touched in 90 days (2026-12-12). 91% of them were touched once
# (bulk fixture additions), so p90 over all files is 1 and flags every re-edit:
#   commits per file, p90/p95/p99 = 1/2/5
#   commits per file among the 859 files touched twice or more, p50/p75/p90/p95 = 2/3/5/6
#   fix commits (subject starts "fix") per file among the 475 files with a fix, p90/p95/p99 = 2/3/4
# CHURN_COMMITS_THRESHOLD is the p99 of all files (also the p90 of re-edited files): 62 files exceed it.
# FIX_COMMITS_THRESHOLD is the p95 of files with a fix: 13 files exceed it.
CHURN_COMMITS_THRESHOLD = 5
FIX_COMMITS_THRESHOLD = 3
WINDOW_DAYS = 90

RISK_FILE = "risk.json"
CODEOWNERS_PATHS = (
    ".github/CODEOWNERS",
    "CODEOWNERS",
    "docs/CODEOWNERS",
)  # GitHub order
CHURN_ID = "churn"
FIX_CHURN_ID = "fix-churn"
OWNED_PATH_ID = "owned-path"

SECURITY_PATH_ID = "security-path"
# Words that mark authentication, authorization, secrets, and crypto code. A path
# fires when any directory or file name, split at `.`, `_` and `-`, has one of
# them as a whole part, ignoring case (`auth/`, `user_auth_store.py`,
# `local.auth.ts`, `jwt-utils.ts`). A word inside a longer word stays quiet:
# `author_list.py`, `tokenizer.py`, and `oracle.py` do not fire.
_SECURITY_WORDS = frozenset(
    {
        "auth", "authn", "authz", "oauth", "login", "session", "sessions", "jwt",
        "token", "tokens", "crypto", "secret", "secrets", "password", "passwords",
        "permission", "permissions", "acl",
    }
)  # fmt: skip
_NAME_PART_SPLIT = re.compile(r"[._-]")


def _has_security_word(path: str) -> bool:
    return any(
        part in _SECURITY_WORDS
        for segment in path.strip("/").split("/")
        for part in _NAME_PART_SPLIT.split(segment.lower())
    )


_ASCII_COUNT = re.compile(r"[0-9]+")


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
        if not (_ASCII_COUNT.fullmatch(added) and _ASCII_COUNT.fullmatch(deleted)):
            return None
        files += 1
        lines += int(added) + int(deleted)
    return files, lines


def large_change(ctx: contract.Ctx) -> contract.Result | None:
    if ctx.dispatch_kind != contract.DISPATCH_REVIEW:
        return None
    try:
        text = (ctx.evidence_dir / contract.NUMSTAT_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    totals = parse_numstat(text)
    if totals is None:
        return None
    files, lines = totals
    if files <= LARGE_CHANGE_FILES_THRESHOLD and lines <= LARGE_CHANGE_LINES_THRESHOLD:
        return None
    return contract.Result(
        id=LARGE_CHANGE_ID,
        kind=contract.KIND_STEP,
        base=contract.BASE_START,
        tier=None,
        evidence=f"{files} files (limit {LARGE_CHANGE_FILES_THRESHOLD}), {lines} lines (limit {LARGE_CHANGE_LINES_THRESHOLD})",
    )


def _risk_rows(data: object) -> list[tuple[str, float]] | None:
    """`(path, count)` rows from parsed risk JSON, or None when no shape matches."""
    if isinstance(data, dict) and "files" in data:
        data = data["files"]
    if isinstance(data, dict):
        entries = [{"path": path, "count": value} for path, value in data.items()]
    elif isinstance(data, list):
        entries = [e for e in data if isinstance(e, dict)]
    else:
        return None
    rows = []
    for entry in entries:
        path = entry.get("path")
        count = entry.get("count", entry.get("churn", entry.get("commits_90d")))
        if isinstance(count, dict):
            count = count.get("churn", count.get("commits_90d"))
        if (
            isinstance(path, str)
            and isinstance(count, (int, float))
            and not isinstance(count, bool)
        ):
            rows.append((path_patterns.normalize_path(path), count))
    return rows


def _scope(ctx: contract.Ctx) -> list[str]:
    return [path_patterns.normalize_path(path) for path in ctx.scope_files]


def _step_result(signal_id: str, reasons: list[str]) -> contract.Result | None:
    if not reasons:
        return None
    return contract.Result(
        id=signal_id,
        kind=contract.KIND_STEP,
        base=contract.BASE_START,
        tier=None,
        evidence="; ".join(reasons),
    )


def _history(ctx: contract.Ctx, scope: list[str]) -> dict[str, tuple[int, int]]:
    """Per scope file, `(commits, fix commits)`; one git read serves every signal."""
    return ctx.memo(
        "window-history", lambda: window_history(ctx.root, scope, ctx.clock())
    )


def churn(ctx: contract.Ctx) -> contract.Result | None:
    scope = _scope(ctx)
    try:
        text = (ctx.evidence_dir / RISK_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        history = _history(ctx, scope)
        return _step_result(
            CHURN_ID,
            [
                f"{path}: {history[path][0]} commits in {WINDOW_DAYS}d "
                f"(limit {CHURN_COMMITS_THRESHOLD})"
                for path in scope
                if history[path][0] > CHURN_COMMITS_THRESHOLD
            ],
        )
    except (OSError, UnicodeDecodeError):
        return None
    try:
        rows = _risk_rows(json.loads(text))
    except ValueError:
        return None
    return _step_result(
        CHURN_ID,
        [
            f"{path}: {count} commits (limit {CHURN_COMMITS_THRESHOLD})"
            for path, count in rows or []
            if path in scope and count > CHURN_COMMITS_THRESHOLD
        ],
    )


def fix_churn(ctx: contract.Ctx) -> contract.Result | None:
    scope = _scope(ctx)
    history = _history(ctx, scope)
    return _step_result(
        FIX_CHURN_ID,
        [
            f"{path}: {history[path][1]} fix commits in {WINDOW_DAYS}d "
            f"(limit {FIX_COMMITS_THRESHOLD})"
            for path in scope
            if history[path][1] > FIX_COMMITS_THRESHOLD
        ],
    )


def owned_path(ctx: contract.Ctx) -> contract.Result | None:
    patterns = [p for p in read_codeowners_patterns(ctx.root) if not _is_catch_all(p)]
    return _step_result(
        OWNED_PATH_ID,
        [
            f"{path}: matches a non-catch-all CODEOWNERS pattern"
            for path in _scope(ctx)
            if path_patterns.match_path_patterns(patterns, path)
        ],
    )


REVIEW_CONTEXT_FILE = "REVIEW-CONTEXT.md"
_SECURITY_PATHS_LINE = re.compile(
    r"^[ \t]*(?:#+[ \t]*|[-*+][ \t]+)?(?:\*\*)?security paths"
    r"(?:\*\*)?(?::(?:\*\*)?[ \t]*(?P<rest>.*)|[ \t]*$)",
    re.IGNORECASE,
)
_BULLET = re.compile(r"^[ \t]*[-*+][ \t]+(?P<text>.*)$")


def read_security_paths(root: Path) -> list[str]:
    """Globs from the `Security paths` entry of the root `REVIEW-CONTEXT.md`.

    The list may follow `Security paths:` on the same line (comma separated), sit
    in bullets under it, or both. A heading, bold label, or bullet may introduce
    it. The list ends at the next line that is not a bullet or blank. Each entry
    is its first word with backticks removed, so a trailing description is ignored.
    A bullet is split at commas only when no part has a description; otherwise the
    bullet is one entry. A missing or unreadable file gives `[]`.
    """
    try:
        lines = (root / REVIEW_CONTEXT_FILE).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    items: list[str] = []
    in_list = False
    for line in lines:
        label = _SECURITY_PATHS_LINE.match(line)
        if label:
            in_list = True
            items.extend(_first_words((label.group("rest") or "").split(",")))
            continue
        bullet = _BULLET.match(line)
        if in_list and bullet:
            items.extend(_bullet_entries(bullet.group("text")))
        elif in_list and line.strip():
            in_list = False
    return items


def _first_words(pieces: list[str]) -> list[str]:
    words = (piece.replace("`", " ").split() for piece in pieces)
    return [fields[0] for fields in words if fields]


def _bullet_entries(text: str) -> list[str]:
    pieces = text.split(",")
    if all(len(piece.replace("`", " ").split()) <= 1 for piece in pieces):
        return _first_words(pieces)
    return _first_words([text])


def security_path(ctx: contract.Ctx) -> contract.Result | None:
    patterns = read_security_paths(ctx.root)
    hits = []
    for path in map(path_patterns.normalize_path, ctx.scope_files):
        if path_patterns.match_path_patterns(patterns, path):
            hits.append(f"{path}: matches {REVIEW_CONTEXT_FILE}")
        elif _has_security_word(path):
            hits.append(f"{path}: matches the default security words")
    if not hits:
        return None
    return contract.Result(
        id=SECURITY_PATH_ID,
        kind=contract.KIND_FLOOR,
        base=contract.BASE_START,
        tier=tier_ladder.OPUS,
        evidence="; ".join(hits),
    )


_FIX_SUBJECT = re.compile(r"fix(?![a-z])", re.IGNORECASE)


_COMMIT_MARK = "\x01"


def _tally_commit_log(log: str, wanted: frozenset[str]) -> dict[str, tuple[int, int]]:
    """Per path in `wanted`, `(commits, fix commits)` from the output of
    `git log -z --name-only --format=<mark>%s`: one chunk per commit, holding
    its subject then the files it touched."""
    commits: Counter[str] = Counter()
    fixes: Counter[str] = Counter()
    for chunk in log.split(_COMMIT_MARK)[1:]:
        subject, _, listing = chunk.partition("\0")
        touched = wanted.intersection(listing.removeprefix("\n").split("\0"))
        is_fix = bool(_FIX_SUBJECT.match(subject))
        commits.update(touched)
        if is_fix:
            fixes.update(touched)
    return {path: (commits[path], fixes[path]) for path in wanted}


def window_history(
    root: Path, paths: list[str], now: float
) -> dict[str, tuple[int, int]]:
    """Per path, `(commits, fix commits)` touching it in the `WINDOW_DAYS` before `now`.

    One `git log` covers every path. `(0, 0)` for each path when `root` is not a
    git repository or git is unavailable.
    """
    wanted = frozenset(paths)
    none = {path: (0, 0) for path in wanted}
    if not wanted:
        return none
    since = datetime.fromtimestamp(
        now - WINDOW_DAYS * contract.SECONDS_PER_DAY, tz=timezone.utc
    )
    until = datetime.fromtimestamp(now, tz=timezone.utc)
    try:
        done = subprocess.run(
            [
                "git",
                "log",
                "--no-merges",
                "--no-renames",
                "--relative",
                "-z",
                "--name-only",
                f"--format={_COMMIT_MARK}%s",
                f"--since={since.isoformat()}",
                f"--until={until.isoformat()}",
            ],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return none
    if done.returncode != 0:
        return none
    return _tally_commit_log(done.stdout, wanted)


def read_codeowners_patterns(root: Path) -> list[str]:
    """Patterns that have at least one owner, from the first CODEOWNERS file found."""
    for relative in CODEOWNERS_PATHS:
        try:
            text = (root / relative).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        patterns = []
        for line in text.splitlines():
            fields = line.split("#", 1)[0].split()
            if len(fields) >= 2:
                patterns.append(fields[0])
        return patterns
    return []


def _is_catch_all(pattern: str) -> bool:
    """True for a pattern made only of `*` and `/` (`*`, `/*`, `**`, `/**`, `**/*`)."""
    return bool(pattern) and not pattern.strip("*/")


SIGNALS = [large_change, churn, fix_churn, owned_path, security_path]
