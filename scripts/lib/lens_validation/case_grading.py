"""The grading spec every arm of one lens case shares.

A lens case is graded by `finding_ids` constraints, never by a lens rule ID, so a
baseline that words a finding its own way still matches. Most existing lens cases
are `verdict` blocks, so a verdict block is converted to equivalent constraints:
its `mustMention` keywords become `allOf` entries and its required severities
become `severityAnyOf`. A `category` is a lens rule ID and is dropped.
"""

from __future__ import annotations

from dataclasses import dataclass

from model_effort.errors import UsageError
from model_effort.grader_config import entry_grader

FINDING_IDS = "finding_ids"
VERDICT = "verdict"
FINDINGS_FIELD = "issues"
DERIVED_ID = "derived-from-verdict"
CLEAN_STATUS = "pass"


@dataclass(frozen=True)
class CaseGrading:
    """The `finding_ids` spec for one case and whether the case expects no finding.

    `clean` is true for a case that expects no finding: any finding an arm
    reports on it is a false positive.
    """

    spec: dict
    clean: bool


def grading_spec(lens: str, expected_entry: dict) -> CaseGrading:
    """The grading every arm uses for one case of `lens`.

    A baseline arm is not an agent with an entry of its own, so it takes the
    lens's block. A `finding_ids` block is used as is; a `verdict` block is
    converted.

    Raises:
        UsageError: the entry has no block for `lens`, the block uses another
            grader, or a verdict block has no `mustMention` keyword to derive a
            finding from.
    """
    case = expected_entry.get("fixture")
    block = expected_entry.get("agents", {}).get(lens)
    if block is None:
        raise UsageError(f"case {case!r} has no expected block for lens {lens!r}")
    grader = entry_grader(block)
    if grader == FINDING_IDS:
        return CaseGrading(block, clean=not block.get("expectedFindingIds"))
    if grader != VERDICT:
        raise UsageError(
            f"case {case!r}: lens {lens!r} is graded by {grader!r}; "
            f"a lens validation case needs `{FINDING_IDS}` or `{VERDICT}`"
        )
    if block.get("expectedStatus") == CLEAN_STATUS:
        return CaseGrading(_clean_spec(), clean=True)
    return CaseGrading(_finding_spec(case, lens, block), clean=False)


def _base_spec() -> dict:
    return {"requiredFields": [FINDINGS_FIELD], "findingFields": [FINDINGS_FIELD]}


def _clean_spec() -> dict:
    return {**_base_spec(), "maxFindings": 0}


def _finding_spec(case: str | None, lens: str, block: dict) -> dict:
    keywords = block.get("mustMention", [])
    if not keywords:
        raise UsageError(
            f"case {case!r}: the verdict block for lens {lens!r} has no `mustMention` "
            "keyword, so no finding can be derived from it"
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
