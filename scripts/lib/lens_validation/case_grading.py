"""The grading spec every arm of one lens case shares.

A lens case is graded by `finding_ids` constraints, never by a lens rule ID, so a
baseline that words a finding its own way still matches. Most existing lens cases
are `verdict` blocks, so a verdict block is converted to equivalent constraints:
its `mustMention` keywords become `allOf` entries and its required severities
become `severityAnyOf`. A `category` is a lens rule ID and is dropped.

The conversion differs from the verdict grader, so a baseline that words a
finding its own way is held to the same constraints as the lens:

- A clean case means an error or a warning is a false positive. A suggestion
  is not: a thorough reviewer always finds some improvement. The verdict grader
  tolerates a suggestion on a `pass` case only when the output is `warn`
  with suggestions alone and the entry's `issueCount` window admits them.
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
TOLERATED_SEVERITIES = ("suggestion",)
# A clean block's own per-severity cap and verdict say "no finding at all", which a
# suggestion breaks. `_clean_caps()` overwrites its `maxFindings` and `ignoreSeverities`.
_CLEAN_BLOCK_DROPPED_KEYS = ("maxBySeverity", "expectedStatus")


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

    An error or warning an arm reports on a case that `expects_no_finding` is a
    false positive. A suggestion is not: a thorough reviewer always finds some
    improvement in non-trivial code, so a cap of zero cannot be met.
    """

    spec: dict
    expects_no_finding: bool  # no error or warning; a suggestion is tolerated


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
        return CaseGrading(_as_clean_block(block), expects_no_finding=True)
    if grader != VERDICT:
        raise UnconvertibleCaseError(
            case,
            f"lens {lens!r} is graded by {grader!r}; "
            f"a lens validation case needs `{FINDING_IDS}` or `{VERDICT}`",
        )
    if block.get("expectedStatus") == CLEAN_STATUS:
        return CaseGrading(_clean_spec(), expects_no_finding=True)
    return CaseGrading(_finding_spec(case, lens, block), expects_no_finding=False)


def _as_clean_block(block: dict) -> dict:
    """A clean case's block where an error or warning is a violation, whatever caps or status it set.

    A report of suggestions alone has status `warn`, so an `expectedStatus` of `pass` would fail it.
    """
    return {
        **{
            key: value
            for key, value in block.items()
            if key not in _CLEAN_BLOCK_DROPPED_KEYS
        },
        **_clean_caps(),
    }


def _clean_caps() -> dict:
    """No finding counts against a clean case except a tolerated suggestion.

    Counting everything else fails closed: a severity the output contract does not
    name, such as `critical`, is a false positive too.
    """
    return {"maxFindings": 0, "ignoreSeverities": list(TOLERATED_SEVERITIES)}


def _base_spec() -> dict:
    return {"requiredFields": [FINDINGS_FIELD], "findingFields": [FINDINGS_FIELD]}


def _clean_spec() -> dict:
    return {**_base_spec(), **_clean_caps()}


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
