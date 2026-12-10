"""The committed approval a live lens run needs: a human approved this estimate, and HEAD holds the record.

A record is `<approvals dir>/<estimate hash>.json` with the approver, the approved
dollars, the issue comment the approval was given in, the estimate's hash and the
lenses it covers. A live run recomputes the estimate and refuses unless a record
that is committed at HEAD, and unchanged since, names that hash and approves at
least its total. A record that is only staged, edited after it was committed, or
a symlink is not an approval, and the record is read from HEAD, never from the
working tree. The approvals directory must lie inside this repository: a record
in a repository of its own approves nothing.

An approval approves an estimate, not one run: running the identical estimate
again is covered by the same record. Any change to the lenses, cases, trials or
prices changes the hash and needs a new approval.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from model_effort.errors import UsageError
from model_effort.formatting import format_usd
from model_effort.paths import REPO_ROOT, relative_to_repo

from .estimate import SweepEstimate

APPROVALS_DIR = REPO_ROOT / "evals" / "lens-validation" / "approvals"
# A run may spend this much more than the approved amount before it stops.
SPEND_CEILING_MARGIN = 0.10
RECORD_FIELDS = ("approver", "approved_usd", "issue_comment_url", "hash", "lenses")

NO_APPROVAL = "no approval"
ESTIMATE_CHANGED = "estimate changed"
OVER_APPROVED = "over approved USD"
NOT_COMMITTED = "approval not committed"
SYMLINKED = "approval is a symlink"
OUTSIDE_REPO = "approvals directory outside the repository"
GIT_UNAVAILABLE = "git unavailable"


@dataclass(frozen=True)
class ApprovalRecord:
    approver: str
    approved_usd: float
    issue_comment_url: str
    hash: str
    lenses: tuple[str, ...]

    @property
    def ceiling_usd(self) -> float:
        """What a run may spend before it stops: the approved amount plus the margin."""
        return self.approved_usd * (1 + SPEND_CEILING_MARGIN)


def require_approval(estimate: SweepEstimate, approvals_dir: Path) -> ApprovalRecord:
    """The approval record for `estimate`, or a refusal that says why and how to fix it.

    Raises:
        UsageError: the approvals directory is outside the repository, no record
            names this estimate, the record is a symlink or is for a different
            estimate, HEAD does not hold it as it is now, git cannot be run, or
            it approves less than the estimate.
    """
    _require_inside_repo(approvals_dir)
    path = approvals_dir / f"{estimate.hash}.json"
    shown = relative_to_repo(path)
    total = format_usd(estimate.grand_total_usd)
    if not path.is_file():
        earlier = _records_for(estimate, approvals_dir)
        if earlier:
            raise _refusal(
                ESTIMATE_CHANGED,
                f"{', '.join(earlier)} approved an estimate for these lenses, but "
                f"the estimate is now {estimate.hash} ({total})",
                "run --estimate-only, post the new estimate on the issue, and "
                f"commit a record at {shown} once it is approved",
            )
        raise _refusal(
            NO_APPROVAL,
            f"no record at {shown} for the estimate of {total}",
            "run --estimate-only, post the estimate on the issue, and commit an "
            f"approval record at {shown} once a human approves it ({_fields_hint()})",
        )
    if path.is_symlink():
        raise _refusal(
            SYMLINKED,
            f"{shown} is a symlink, so its content is not what HEAD holds",
            "replace it with a regular file holding the record, and commit it",
        )
    committed_text = _committed_text(path, shown)
    if committed_text is None:
        raise _refusal(
            NOT_COMMITTED,
            f"HEAD does not hold {shown} as it is now",
            f"run: git add {shown}, then git commit it",
        )
    record = _parse_record(committed_text, shown)
    if record.hash != estimate.hash:
        raise _refusal(
            ESTIMATE_CHANGED,
            f"{shown} records the hash {record.hash}, not {estimate.hash}",
            "fix the record's hash, or approve the current estimate in a new record",
        )
    if estimate.grand_total_usd > record.approved_usd:
        raise _refusal(
            OVER_APPROVED,
            f"{shown} names this estimate ({total}) but {record.approver} "
            f"approved only {format_usd(record.approved_usd)}, less than the "
            "estimate it approves",
            "raise approved_usd in the record to at least the estimate, and commit it",
        )
    return record


def _refusal(reason: str, detail: str, fix: str) -> UsageError:
    return UsageError(f"{reason}: {detail}. To fix: {fix}")


def _fields_hint() -> str:
    return f"a JSON object with {', '.join(RECORD_FIELDS)}"


def _require_inside_repo(approvals_dir: Path) -> None:
    """Refuse a directory outside this repository: a record there is self-written, not reviewed."""
    if not approvals_dir.resolve().is_relative_to(REPO_ROOT.resolve()):
        raise _refusal(
            OUTSIDE_REPO,
            f"{approvals_dir} is not inside {REPO_ROOT}",
            f"use a directory under {REPO_ROOT}, such as "
            f"{relative_to_repo(APPROVALS_DIR)}",
        )


def _committed_text(path: Path, shown: str) -> str | None:
    """The text of `path` at HEAD of this repository, or None unless neither the index nor the working tree differs from it.

    Git runs at the repository root on the path relative to it, so a file in a
    nested repository or submodule is no blob of this repository's HEAD.

    Raises:
        UsageError: git cannot be run.
    """
    relative = (path.parent.resolve() / path.name).relative_to(REPO_ROOT.resolve())
    spec = relative.as_posix()
    held = _git(shown, "show", f"HEAD:./{spec}")
    if held.returncode != 0:
        return None
    if _git(shown, "diff", "--quiet", "HEAD", "--", spec).returncode != 0:
        return None
    try:
        return held.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _git(shown: str, *args: str) -> subprocess.CompletedProcess[bytes]:
    """`git <args>` run at the root of this repository."""
    try:
        return subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, check=False
        )
    except OSError as error:
        raise _refusal(
            GIT_UNAVAILABLE,
            f"git cannot be run to check that {shown} is committed ({error})",
            "install git and put it on PATH",
        ) from error


def _records_for(estimate: SweepEstimate, approvals_dir: Path) -> list[str]:
    """The hashes of the records in `approvals_dir` that approve these lenses."""
    lenses = tuple(sorted(lens.lens for lens in estimate.lenses))
    found = []
    for path in sorted(approvals_dir.glob("*.json")):
        try:
            record = _read_record(path)
        except UsageError:
            continue
        if tuple(sorted(record.lenses)) == lenses:
            found.append(record.hash)
    return found


def _read_record(path: Path) -> ApprovalRecord:
    shown = relative_to_repo(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(
            f"approval record {shown} cannot be read: {error}. To fix: make it "
            f"{_fields_hint()}"
        ) from error
    return _parse_record(text, shown)


def _parse_record(text: str, shown: str) -> ApprovalRecord:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise UsageError(
            f"approval record {shown} cannot be read: {error}. To fix: make it "
            f"{_fields_hint()}"
        ) from error
    missing = [
        field
        for field in RECORD_FIELDS
        if not isinstance(data, dict) or field not in data
    ]
    if missing or not _has_valid_types(data):
        raise UsageError(
            f"approval record {shown} is malformed (check {', '.join(missing or RECORD_FIELDS)}). "
            f"To fix: make it {_fields_hint()}"
        )
    return ApprovalRecord(
        approver=data["approver"],
        approved_usd=float(data["approved_usd"]),
        issue_comment_url=data["issue_comment_url"],
        hash=data["hash"],
        lenses=tuple(data["lenses"]),
    )


def _has_valid_types(data: dict) -> bool:
    approved = data["approved_usd"]
    return (
        all(
            isinstance(data[key], str)
            for key in ("approver", "issue_comment_url", "hash")
        )
        and isinstance(approved, (int, float))
        and not isinstance(approved, bool)
        and approved >= 0
        and isinstance(data["lenses"], list)
        and all(isinstance(lens, str) for lens in data["lenses"])
    )
