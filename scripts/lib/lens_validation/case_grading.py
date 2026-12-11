"""The grading spec every arm of one lens case shares.

A lens case is graded by `finding_ids` constraints, never by a lens rule ID, so a
baseline that words a finding its own way still matches. Most existing lens cases
are `verdict` blocks, so a verdict block is converted to equivalent constraints:
its `mustMention` keywords become `allOf` entries and its required severities
become `severityAnyOf`. A `category` is a lens rule ID and is dropped.

The conversion is deliberately stricter than the verdict grader, so a baseline
that words a finding its own way is held to the same constraints as the lens:

- A clean case means any finding is a false positive. The verdict grader
  tolerates a suggestion on a `pass` case; here a suggestion is a finding.
- The `mustMention` keywords must all appear in one finding. The verdict grader
  looks for them across the findings and the summary together.
- The summary is not searched, only the findings.
"""

from __future__ import annotations

from dataclasses import dataclass

from model_effort.errors import UsageError
from model_effort.grader_config import AGENTS_KEY, entry_grader

FINDING_IDS = "finding_ids"
VERDICT = "verdict"
FINDINGS_FIELD = "issues"
DERIVED_ID = "derived-from-verdict"
CLEAN_STATUS = "pass"


class UnconvertibleCaseError(UsageError):
    """A case's expected block cannot be turned into grading constraints.

    `reason` says why without naming the case; the message names both.
    """

    def __init__(self, case: str | None, reason: str) -> None:
        self.reason = reason
        super().__init__(f"case {case!r}: {reason}")


@dataclass(frozen=True)
class CaseGrading:
    """The `finding_ids` spec for one case and whether the case expects no finding.

    Any finding an arm reports on a case that `expects_no_finding` is a false
    positive.
    """

    spec: dict
    expects_no_finding: bool


def grading_spec(lens: str, expected_entry: dict) -> CaseGrading:
    """The grading every arm uses for one case of `lens`.

    A baseline arm is not an agent with an entry of its own, so it takes the
    lens's block. A `finding_ids` block is used as is; a `verdict` block is
    converted.

    Raises:
        UnconvertibleCaseError: the entry has no block for `lens`, the block uses
            another grader, or a verdict block has no `mustMention` keyword to
            derive a finding from.
    """
    case = expected_entry.get("fixture")
    block = expected_entry.get(AGENTS_KEY, {}).get(lens)
    if block is None:
        raise UnconvertibleCaseError(
            case, f"it has no expected block for lens {lens!r}"
        )
    grader = entry_grader(block)
    if grader == FINDING_IDS:
        if block.get("expectedFindingIds"):
            return CaseGrading(block, expects_no_finding=False)
        return CaseGrading(_without_caps(block), expects_no_finding=True)
    if grader != VERDICT:
        raise UnconvertibleCaseError(
            case,
            f"lens {lens!r} is graded by {grader!r}; "
            f"a lens validation case needs `{FINDING_IDS}` or `{VERDICT}`",
        )
    if block.get("expectedStatus") == CLEAN_STATUS:
        return CaseGrading(_clean_spec(), expects_no_finding=True)
    return CaseGrading(_finding_spec(case, lens, block), expects_no_finding=False)


def _without_caps(block: dict) -> dict:
    """A clean case's block with every finding a violation, whatever caps the block set."""
    return {
        **{key: value for key, value in block.items() if key != "maxBySeverity"},
        "maxFindings": 0,
    }


def _base_spec() -> dict:
    return {"requiredFields": [FINDINGS_FIELD], "findingFields": [FINDINGS_FIELD]}


def _clean_spec() -> dict:
    return {**_base_spec(), "maxFindings": 0}


def _finding_spec(case: str | None, lens: str, block: dict) -> dict:
    keywords = block.get("mustMention", [])
    if not keywords:
        raise UnconvertibleCaseError(
            case,
            f"the verdict block for lens {lens!r} has no `mustMention` keyword, so no "
            "finding can be derived from it",
        )
    expected: dict = {"id": DERIVED_ID, "fields": [FINDINGS_FIELD], "allOf": keywords}
    severities = _required_severities(block)
    if severities:
        expected["severityAnyOf"] = severities
    return {**_base_spec(), "expectedFindingIds": [expected]}


def _required_severities(block: dict) -> list[str]:
    listed = [finding["severity"] for finding in block.get("expectedFindings", [])]
    if not listed:
        listed = [
            severity
            for severity, count in block.get("severities", {}).items()
            if count.get("min", 0) >= 1
        ]
    return list(dict.fromkeys(listed))
