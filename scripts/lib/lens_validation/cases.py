"""The cases one lens run covers, and the grading every arm shares on each.

A lens's own cases are the `evals/expected` entries with a block for the lens,
finding and clean alike. A baseline arm runs those and any case the operator
adds; the lens arm runs only its own. Every arm is graded by one case's
`finding_ids` constraints (see `case_grading`), so the cases are written out
again as graded entries that all name the lens under test: the harness grades
`agents[lens]` of the entry, whichever lens block the constraints came from.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

from model_effort.errors import UsageError
from model_effort.fixtures import expected_entries, fixture_index
from model_effort.grader_config import AGENTS_KEY

from .case_grading import (
    FINDING_IDS,
    CaseGrading,
    UnconvertibleCaseError,
    grading_spec,
)


@dataclass(frozen=True)
class LensCase:
    """One case, and the lens whose expected block its grading came from."""

    case_id: str
    grading_lens: str
    grading: CaseGrading
    task: str | None = None


@dataclass(frozen=True)
class UnconvertibleCase:
    """A case of the lens left out of the run, and why its block cannot be turned into grading constraints."""

    case_id: str
    reason: str


@dataclass(frozen=True)
class LensCases:
    """Every case a baseline arm runs, the lens's own first; `own_case_ids` are the lens arm's.

    `unconvertible` are the lens's own cases whose block cannot be turned into
    grading constraints and so are not run.
    """

    entries: tuple[LensCase, ...]
    own_case_ids: frozenset[str]
    unconvertible: tuple[UnconvertibleCase, ...] = ()

    @property
    def case_ids(self) -> tuple[str, ...]:
        return tuple(case.case_id for case in self.entries)


def select_cases(
    lens: str,
    roster: Collection[str],
    expected_dir: Path,
    fixtures_dir: Path,
    extra_case_ids: Sequence[str] = (),
    only_case_ids: Collection[str] | None = None,
) -> LensCases:
    """The lens's own cases, then each extra case from another lens's category.

    With `only_case_ids`, the lens's own cases are only those named; each must
    be one of the lens's own cases.

    A case is runnable when its expected entry and its fixture both exist. An
    extra case is graded by the first lens in `roster`, in sorted order, that
    has a block in its entry.

    A case of the lens's own whose block cannot be converted is skipped and
    listed in `unconvertible`; an extra case that cannot be converted is an error.

    Raises:
        UsageError: the lens has no convertible case, an extra case is not
            runnable, cannot be converted or has no block for a lens in `roster`,
            or an expected entry is not valid JSON.
    """
    index = fixture_index(fixtures_dir)
    own_entries = expected_entries(lens, expected_dir)
    candidate_case_ids = sorted(case_id for case_id in own_entries if case_id in index)
    if only_case_ids is not None:
        unknown = sorted(set(only_case_ids) - set(candidate_case_ids))
        if unknown:
            raise UsageError(
                f"not a runnable case of lens {lens!r}: {', '.join(unknown)}"
            )
        candidate_case_ids = [c for c in candidate_case_ids if c in only_case_ids]
    entries, unconvertible = [], []
    for case_id in candidate_case_ids:
        try:
            entries.append(_case(case_id, lens, own_entries[case_id]))
        except UnconvertibleCaseError as error:
            unconvertible.append(UnconvertibleCase(case_id, error.reason))
    if not entries:
        raise UsageError(
            f"no case for lens {lens!r}: no evals/expected entry with an "
            f"{AGENTS_KEY}.{lens} block and a fixture of the same name can be "
            "turned into grading constraints"
            + "".join(f"; {case.case_id}: {case.reason}" for case in unconvertible)
        )
    own_case_ids = {case.case_id for case in entries}
    unrunnable = {case.case_id: case.reason for case in unconvertible}
    for case_id in dict.fromkeys(extra_case_ids):
        if case_id in own_case_ids:
            continue
        if case_id in unrunnable:
            raise UnconvertibleCaseError(case_id, unrunnable[case_id])
        entry = _read_entry(expected_dir, case_id, index)
        entries.append(_case(case_id, _grading_lens(case_id, entry, roster), entry))
    return LensCases(tuple(entries), frozenset(own_case_ids), tuple(unconvertible))


def graded_entry(lens: str, case: LensCase) -> dict:
    """The expected entry that makes the harness grade `case` by its shared constraints.

    The block is keyed by `lens`, the agent the run names, whichever lens it came from.
    """
    block = {
        **case.grading.spec,
        "grader": FINDING_IDS,
        **({"clean": True} if case.grading.expects_no_finding else {}),
        **({"task": case.task} if case.task is not None else {}),
    }
    return {"fixture": case.case_id, AGENTS_KEY: {lens: block}}


def write_graded_entries(lens: str, cases: LensCases, directory: Path) -> None:
    """Write `<case_id>.json` for each case into `directory`."""
    for case in cases.entries:
        (directory / f"{case.case_id}.json").write_text(
            json.dumps(graded_entry(lens, case)), encoding="utf-8"
        )


def _case(case_id: str, grading_lens: str, entry: dict) -> LensCase:
    task = entry[AGENTS_KEY][grading_lens].get("task")
    return LensCase(
        case_id=case_id,
        grading_lens=grading_lens,
        grading=grading_spec(grading_lens, entry),
        task=task if isinstance(task, str) and task.strip() else None,
    )


def _read_entry(expected_dir: Path, case_id: str, index: dict) -> dict:
    path = expected_dir / f"{case_id}.json"
    if case_id not in index or not path.is_file():
        raise UsageError(
            f"unknown case {case_id!r}: it needs both an evals/expected entry and a fixture"
        )
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise UsageError(
            f"malformed expected entry {path}: {error}. Fix the JSON."
        ) from error


def _grading_lens(case_id: str, entry: dict, roster: Collection[str]) -> str:
    in_scope = sorted(name for name in entry.get(AGENTS_KEY, {}) if name in roster)
    if not in_scope:
        raise UsageError(
            f"case {case_id!r} has no block for a lens the selector can return, so no "
            "lens's constraints can grade it"
        )
    return in_scope[0]
