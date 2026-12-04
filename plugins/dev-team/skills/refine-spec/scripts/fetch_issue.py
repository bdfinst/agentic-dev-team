"""Fetch a GitHub issue body for /refine-spec, or record why it failed.

`--issue owner/repo#n --out F` runs `gh api` without a shell and writes the
issue body to `F`. On any failure it writes nothing to `F`, records the cause
on line 1 and the remedy on line 2 of `F.error` (gh's own error line follows
on line 3 when there is one), prints them, and exits 2. A later check reads
`F.error` to report every failed source in one message.

This module also holds the one definition of an `owner/repo#n` issue
reference, so the classifier and the fetcher accept and refuse the same
references.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

EXIT_FAILED = 2
ERROR_SUFFIX = ".error"
GH_HOSTNAME = "github.com"
GH_TIMEOUT_SECONDS = 60
_DETAIL_LIMIT = 200

_ISSUE_REF = re.compile(r"([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9._-]+)#([1-9][0-9]*)")
_DOT_NAMES = (".", "..")
_HTTP_STATUS = re.compile(r"\(HTTP ([0-9]{3})\)")
_BYTE_ORDER_MARK = chr(0xFEFF)

# Lowercase fragments of the gh error text that mean the network is down.
_NETWORK_MARKERS = (
    "error connecting to",
    "dial tcp",
    "no such host",
    "connection refused",
    "i/o timeout",
)

# Failure key -> (cause, remedy). The one table of what a user reads.
CAUSES = {
    "not_found": (
        "not found or not accessible (private or deleted)",
        "check the URL and that gh can read this repo",
    ),
    "auth": ("authentication failed", "run gh auth login"),
    "forbidden": (
        "permission denied or rate limited",
        "check your access, or wait and retry",
    ),
    "server": ("GitHub error (HTTP {status})", "retry later"),
    "unexpected_status": (
        "unexpected response (HTTP {status})",
        "open the URL in a browser to check it",
    ),
    "unexpected_body": (
        "unexpected response (not an issue)",
        "open the URL in a browser to check it",
    ),
    "gh_failed": (
        "gh failed without an HTTP status",
        "run gh auth status, then retry",
    ),
    "network": ("network failure", "check your connection and retry"),
    "no_gh": ("gh is not installed", "install it from https://cli.github.com"),
    "gh_unrunnable": ("gh could not be run", "check that gh is executable"),
    "empty": ("issue body is empty", "add the spec to the issue body"),
    "pull_request": ("{ref} is a pull request, not an issue", "pass an issue URL"),
    "bad_ref": ("{ref} is not an issue reference", "pass an owner/repo#number issue"),
}


@dataclass(frozen=True)
class IssueRef:
    owner: str
    repo: str
    number: str

    @property
    def label(self) -> str:
        return f"{self.owner}/{self.repo}#{self.number}"


@dataclass(frozen=True)
class FetchFailure:
    """Why an issue could not be used; `detail` is gh's own error line."""

    cause: str
    remedy: str
    detail: str = ""

    def describe(self, label: str) -> str:
        """The message a user reads: the cause, the remedy, and gh's own line."""
        message = f"{label}: {self.cause}; {self.remedy}"
        return f"{message}\n  gh said: {self.detail}" if self.detail else message


def parse_issue_ref(text: str) -> IssueRef | None:
    """Parse `owner/repo#n`; None when it is not a safe issue reference."""
    match = _ISSUE_REF.fullmatch(text)
    if match is None or match.group(2) in _DOT_NAMES:
        return None
    return IssueRef(*match.groups())


def has_text(text: str) -> bool:
    """True when `text` holds more than whitespace and byte-order marks."""
    return bool(text.replace(_BYTE_ORDER_MARK, "").strip())


def failure(key: str, detail: str = "", **fields: str) -> FetchFailure:
    """Build the failure for `key`, filling `{status}` or `{ref}` from `fields`."""
    cause, remedy = CAUSES[key]
    return FetchFailure(cause.format(**fields), remedy.format(**fields), detail)


def error_path(out: Path) -> Path:
    return out.with_name(out.name + ERROR_SUFFIX)


def read_error(out: Path) -> FetchFailure | None:
    """Read the failure recorded beside `out`, or None when there is none."""
    try:
        lines = error_path(out).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if len(lines) < 2 or not lines[0].strip() or not lines[1].strip():
        return None
    return FetchFailure(lines[0], lines[1], lines[2] if len(lines) > 2 else "")


def _failure_for_status(status: int, detail: str) -> FetchFailure:
    keys = {404: "not_found", 401: "auth", 403: "forbidden"}
    if status in keys:
        return failure(keys[status], detail)
    key = "server" if 500 <= status <= 599 else "unexpected_status"
    return failure(key, detail, status=str(status))


def _gh_error_line(stderr: str) -> str:
    for line in stderr.splitlines():
        if line.strip():
            return line.strip()[:_DETAIL_LIMIT]
    return ""


def _gh_failure(stderr: str) -> FetchFailure:
    detail = _gh_error_line(stderr)
    found = _HTTP_STATUS.search(stderr)
    if found:
        return _failure_for_status(int(found.group(1)), detail)
    if any(marker in stderr.lower() for marker in _NETWORK_MARKERS):
        return failure("network", detail)
    return failure("gh_failed", detail)


def _body_of(stdout: bytes, ref: IssueRef) -> str | FetchFailure:
    try:
        data = json.loads(stdout)
    except ValueError:
        return failure("unexpected_body")
    if not isinstance(data, dict):
        return failure("unexpected_body")
    if "pull_request" in data:
        return failure("pull_request", ref=ref.label)
    body = data.get("body")
    if not isinstance(body, str) or not has_text(body):
        return failure("empty")
    return body


def fetch(ref: IssueRef) -> str | FetchFailure:
    """Return the issue body, or the failure to record."""
    argv = [
        "gh",
        "api",
        "--hostname",
        GH_HOSTNAME,
        f"repos/{ref.owner}/{ref.repo}/issues/{ref.number}",
    ]
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=GH_TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        return failure("no_gh")
    except subprocess.TimeoutExpired:
        return failure("network", "gh timed out")
    except OSError:
        return failure("gh_unrunnable")
    if done.returncode != 0:
        return _gh_failure(done.stderr.decode("utf-8", errors="replace"))
    return _body_of(done.stdout, ref)


def _record(out: Path, outcome: str | FetchFailure) -> FetchFailure | None:
    """Write the body, or the failure beside `out`; return the failure."""
    error_file = error_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(outcome, str):
        error_file.unlink(missing_ok=True)
        out.write_text(outcome, encoding="utf-8", newline="")
        return None
    out.unlink(missing_ok=True)
    lines = [outcome.cause, outcome.remedy]
    if outcome.detail:
        lines.append(outcome.detail)
    error_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return outcome


def _one_line(text: str) -> str:
    return " ".join(text.split())


def fetch_to_file(issue: str, out: Path) -> FetchFailure | None:
    """Fetch issue `owner/repo#n` into `out`; return the failure, if any."""
    ref = parse_issue_ref(issue)
    outcome = failure("bad_ref", ref=_one_line(issue)) if ref is None else fetch(ref)
    return _record(out, outcome)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--issue", required=True, help="owner/repo#number")
    parser.add_argument("--out", type=Path, required=True)
    options = parser.parse_args(argv)
    problem = fetch_to_file(options.issue, options.out)
    if problem is None:
        return 0
    print(problem.describe(_one_line(options.issue)), file=sys.stderr)
    return EXIT_FAILED


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
