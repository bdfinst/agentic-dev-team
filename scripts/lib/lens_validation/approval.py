"""The committed approval a live lens run needs: a human approved this estimate, and HEAD holds the record.

A record is `<approvals dir>/<estimate hash>.json` with the approver, the approved
dollars, the issue comment the approval was given in, the estimate's hash and the
lenses it covers. A live run recomputes the estimate and refuses unless a record
that is committed at HEAD, and unchanged since, names that hash and approves at
least its total. A record that is only staged, or edited after it was committed,
is not an approval.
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
        UsageError: no record names this estimate, the record is for a different
            estimate, HEAD does not hold it as it is now, git cannot be run, or
            it approves less than the estimate.
    """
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
    record = _read_record(path)
    if record.hash != estimate.hash:
        raise _refusal(
            ESTIMATE_CHANGED,
            f"{shown} records the hash {record.hash}, not {estimate.hash}",
            "fix the record's hash, or approve the current estimate in a new record",
        )
    if not _is_committed(path, shown):
        raise _refusal(
            NOT_COMMITTED,
            f"HEAD does not hold {shown} as it is now",
            f"run: git add {shown}, then git commit it",
        )
    if estimate.grand_total_usd > record.approved_usd:
        raise _refusal(
            OVER_APPROVED,
            f"the estimate is {total} and {record.approver} approved "
            f"{format_usd(record.approved_usd)}",
            "get the larger amount approved and update the record, or lower "
            "--trials. A record approves only the estimate it names, so an "
            "estimate above its record's amount means the record approves less "
            "than its own estimate",
        )
    return record


def _refusal(reason: str, detail: str, fix: str) -> UsageError:
    return UsageError(f"{reason}: {detail}. To fix: {fix}")


def _fields_hint() -> str:
    return f"a JSON object with {', '.join(RECORD_FIELDS)}"


def _is_committed(path: Path, shown: str) -> bool:
    """True when HEAD holds `path` and neither the index nor the working tree differs from it.

    Raises:
        UsageError: git cannot be run.
    """
    in_head = _git(path, shown, "cat-file", "-e", f"HEAD:./{path.name}")
    if in_head != 0:
        return False
    return _git(path, shown, "diff", "--quiet", "HEAD", "--", path.name) == 0


def _git(path: Path, shown: str, *args: str) -> int:
    """The exit code of `git <args>` run in the directory of `path`."""
    try:
        return subprocess.run(
            ["git", *args], cwd=path.parent, capture_output=True, check=False
        ).returncode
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
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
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
