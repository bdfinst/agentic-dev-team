"""plugins/dev-team/scripts/lib/tier_signals/change_signals.py — change-based signals.

Each signal reads evidence that `escalate_tier.py collect` saved in the
evidence directory. A missing or unreadable file means the signal does not fire.
`escalate_tier.py decide` checks every `*.json` file in the evidence directory
first (`check_evidence_dir`), so a malformed `risk.json` exits 2 before any
signal runs; the unparseable-file handling here covers direct calls only.

`change-risk` reads `risk.json` (saved `get_risk` output) in one of these shapes:

    {"src/a.py": {"churn": 9}, "src/b.py": 2}      path -> number or {"churn": n}
    [{"path": "src/a.py", "churn": 9}, ...]       list of entries
    {"files": <either shape above>}                wrapper object

An entry's count is its `churn` or `commits_90d` field: an int or float, not a
bool. The signal fires for a scope file whose count is greater than `CHURN_N`.
Entries without a path or a numeric count are skipped. When the file exists but no shape matches, the
signal does not fire and the git/CODEOWNERS fallback is not tried. The fallback
runs only when `risk.json` is absent.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import tier_ladder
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

# Per-file thresholds measured with:
#   git log origin/main --no-merges --since=90.days --format=@@%s --name-only
# over 9464 files touched in 90 days (2026-12-12). 91% of them were touched once
# (bulk fixture additions), so p90 over all files is 1 and flags every re-edit:
#   commits per file, p90/p95/p99 = 1/2/5
#   commits per file among the 859 files touched twice or more, p50/p75/p90/p95 = 2/3/5/6
#   fix commits (subject starts "fix") per file among the 475 files with a fix, p90/p95/p99 = 2/3/4
# CHURN_N is the p99 of all files (also the p90 of re-edited files): 62 files exceed it.
# FIX_N is the p95 of files with a fix: 13 files exceed it.
CHURN_N = 5
FIX_N = 3
WINDOW_DAYS = 90

RISK_FILE = "risk.json"
CODEOWNERS_PATHS = (
    ".github/CODEOWNERS",
    "CODEOWNERS",
    "docs/CODEOWNERS",
)  # GitHub order
CHANGE_RISK_ID = "change-risk"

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
            rows.append((_normalize(path), count))
    return rows


def _normalize(path: str) -> str:
    return path.removeprefix("./")


def _root(ctx: contract.Ctx) -> Path:
    return ctx.root or Path.cwd()


def change_risk(ctx: contract.Ctx) -> contract.Result | None:
    scope = [_normalize(path) for path in ctx.scope_files]
    try:
        text = (ctx.evidence_dir / RISK_FILE).read_text(encoding="utf-8")
    except FileNotFoundError:
        return _risk_from_git_and_codeowners(ctx, scope)
    except (OSError, UnicodeDecodeError):
        return None
    try:
        rows = _risk_rows(json.loads(text))
    except ValueError:
        return None
    hot = [
        (path, count) for path, count in rows or [] if path in scope and count > CHURN_N
    ]
    return _change_risk_result(
        [f"{path}: {count} commits (limit {CHURN_N})" for path, count in hot]
    )


def _change_risk_result(reasons: list[str]) -> contract.Result | None:
    if not reasons:
        return None
    return contract.Result(
        id=CHANGE_RISK_ID,
        kind=contract.KIND_STEP,
        base=contract.BASE_START,
        tier=None,
        evidence="; ".join(reasons),
    )


def _risk_from_git_and_codeowners(
    ctx: contract.Ctx, scope: list[str]
) -> contract.Result | None:
    root = _root(ctx)
    patterns = [p for p in read_codeowners_patterns(root) if not _is_catch_all(p)]
    now = ctx.clock()
    reasons = []
    for path in scope:
        commits, fixes = git_history(root, path, now)
        if commits > CHURN_N:
            reasons.append(
                f"{path}: {commits} commits in {WINDOW_DAYS}d (limit {CHURN_N})"
            )
        if fixes > FIX_N:
            reasons.append(
                f"{path}: {fixes} fix commits in {WINDOW_DAYS}d (limit {FIX_N})"
            )
        if codeowners_match(patterns, path):
            reasons.append(f"{path}: matches a non-catch-all CODEOWNERS pattern")
    return _change_risk_result(reasons)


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
    patterns = read_security_paths(_root(ctx))
    hits = []
    for path in map(_normalize, ctx.scope_files):
        if codeowners_match(patterns, path):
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


def git_history(root: Path, path: str, now: float) -> tuple[int, int]:
    """`(commits, fix commits)` touching `path` in the `WINDOW_DAYS` before `now`.

    `(0, 0)` when `root` is not a git repository or git is unavailable.
    """
    since = datetime.fromtimestamp(now - WINDOW_DAYS * 86400, tz=timezone.utc)
    until = datetime.fromtimestamp(now, tz=timezone.utc)
    try:
        done = subprocess.run(
            [
                "git",
                "--literal-pathspecs",
                "log",
                "--no-merges",
                "--format=%s",
                f"--since={since.isoformat()}",
                f"--until={until.isoformat()}",
                "--",
                path,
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
        return 0, 0
    if done.returncode != 0:
        return 0, 0
    subjects = done.stdout.splitlines()
    return len(subjects), sum(1 for s in subjects if _FIX_SUBJECT.match(s))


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


def codeowners_match(patterns: list[str], path: str) -> bool:
    """True when any gitignore-style pattern matches `path` or one of its parent directories.

    A leading or inner `/` anchors the pattern to the repository root; otherwise it
    matches a file or directory name at any depth. A trailing `/` matches directories
    only. `*` and `?` stay within one path segment; `**` crosses segments.
    """
    parts = _normalize(path).strip("/").split("/")
    return any(_matches(pattern, parts) for pattern in patterns)


def _matches(pattern: str, parts: list[str]) -> bool:
    dir_only = pattern.endswith("/")
    body = pattern.strip("/")
    if not body:
        return False
    anchored = "/" in pattern.rstrip("/")
    tokens = _glob_tokens(body)
    for depth in range(1, len(parts) + 1):
        if dir_only and depth == len(parts):
            break
        candidate = "/".join(parts[:depth]) if anchored else parts[depth - 1]
        if _glob_fullmatch(tokens, candidate):
            return True
    return False


_STAR = "*"  # any run of characters within a segment
_ANY = "?"  # one character within a segment
_DEEP = "**"  # any run of characters, `/` included
_DEEP_SLASH = "**/"  # zero or more whole segments


def _glob_tokens(glob: str) -> list[str]:
    """Tokens of a glob: a literal character, or one of `_STAR`, `_ANY`, `_DEEP`, `_DEEP_SLASH`.

    `?` is its own token, `_ANY`, so no literal token is `?` or `*`. A run of two
    or more `*` is one `**`, so a stack of stars adds no tokens.
    """
    tokens = []
    i = 0
    while i < len(glob):
        char = glob[i]
        if char == "*":
            end = i
            while end < len(glob) and glob[end] == "*":
                end += 1
            if end - i == 1:
                tokens.append(_STAR)
            elif glob.startswith("/", end):
                tokens.append(_DEEP_SLASH)
                end += 1
            else:
                tokens.append(_DEEP)
            i = end
        else:
            tokens.append(char)
            i += 1
    return tokens


_SKIPPABLE = (_STAR, _DEEP, _DEEP_SLASH)


def _glob_fullmatch(tokens: list[str], text: str) -> bool:
    """Match `text` against `tokens` by tracking every live token position.

    This costs `len(text) * len(tokens)` at worst, so a pattern with many `*`
    cannot cause the exponential backtracking a regular expression would.
    """

    def skip_empty(states: set[int]) -> set[int]:
        for i in sorted(states):
            if i < len(tokens) and tokens[i] in _SKIPPABLE:
                states.add(i + 1)
        return states

    states = skip_empty({0})
    for char in text:
        following: set[int] = set()
        for i in states:
            if i == len(tokens):
                continue
            token = tokens[i]
            if token == _STAR:
                if char != "/":
                    following.add(i)
            elif token == _DEEP:
                following.add(i)
            elif token == _DEEP_SLASH:
                following.add(i)
                if char == "/":
                    following.add(i + 1)
            elif token == _ANY:
                if char != "/":
                    following.add(i + 1)
            elif token == char:
                following.add(i + 1)
        if not following:
            return False
        states = skip_empty(following)
    return len(tokens) in states


SIGNALS = [large_change, change_risk, security_path]
