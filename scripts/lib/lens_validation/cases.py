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

from .case_grading import (
    FINDING_IDS,
    CaseGrading,
    UngradeableCaseError,
    grading_spec,
)


@dataclass(frozen=True)
class LensCase:
    """One case, and the lens whose expected block its grading came from."""

    stem: str
    grading_lens: str
    grading: CaseGrading
    task: str | None = None


@dataclass(frozen=True)
class SkippedCase:
    """A case of the lens left out of the run, and why its block cannot grade it."""

    stem: str
    reason: str


@dataclass(frozen=True)
class LensCases:
    """Every case a baseline arm runs, the lens's own first; `lens_stems` are the lens arm's.

    `skipped` are the lens's own cases that cannot be graded and so are not run.
    """

    cases: tuple[LensCase, ...]
    lens_stems: frozenset[str]
    skipped: tuple[SkippedCase, ...] = ()

    @property
    def stems(self) -> tuple[str, ...]:
        return tuple(case.stem for case in self.cases)


def select_cases(
    lens: str,
    roster: Collection[str],
    expected_dir: Path,
    fixtures_dir: Path,
    extra_stems: Sequence[str] = (),
) -> LensCases:
    """The lens's own cases, then each extra case from another lens's category.

    A case is runnable when its expected entry and its fixture both exist. An
    extra case is graded by the first lens in `roster`, in sorted order, that
    has a block in its entry.

    A case of the lens's own whose block cannot be graded is skipped and listed in
    `skipped`; an extra case that cannot be graded is an error.

    Raises:
        UsageError: the lens has no gradeable case, an extra case is not runnable,
            cannot be graded or has no block for a lens in `roster`, or an
            expected entry is not valid JSON.
    """
    index = fixture_index(fixtures_dir)
    own_entries = expected_entries(lens, expected_dir)
    own_stems = sorted(stem for stem in own_entries if stem in index)
    cases, skipped = [], []
    for stem in own_stems:
        try:
            cases.append(_case(stem, lens, own_entries[stem]))
        except UngradeableCaseError as error:
            skipped.append(SkippedCase(stem, error.reason))
    if not cases:
        raise UsageError(
            f"no case for lens {lens!r}: no evals/expected entry with an "
            f"agents.{lens} block and a fixture of the same name can be graded"
            + "".join(f"; {case.stem}: {case.reason}" for case in skipped)
        )
    runnable_stems = {case.stem for case in cases}
    unrunnable = {case.stem: case.reason for case in skipped}
    for stem in dict.fromkeys(extra_stems):
        if stem in runnable_stems:
            continue
        if stem in unrunnable:
            raise UngradeableCaseError(stem, unrunnable[stem])
        entry = _read_entry(expected_dir, stem, index)
        cases.append(_case(stem, _grading_lens(stem, entry, roster), entry))
    return LensCases(tuple(cases), frozenset(runnable_stems), tuple(skipped))


def graded_entry(lens: str, case: LensCase) -> dict:
    """The expected entry that makes the harness grade `case` by its shared constraints.

    The block is keyed by `lens`, the agent the run names, whichever lens it came from.
    """
    block = {
        **case.grading.spec,
        "grader": FINDING_IDS,
        **({"clean": True} if case.grading.clean else {}),
        **({"task": case.task} if case.task is not None else {}),
    }
    return {"fixture": case.stem, "agents": {lens: block}}


def write_graded_entries(lens: str, cases: LensCases, directory: Path) -> None:
    """Write `<stem>.json` for each case into `directory`."""
    for case in cases.cases:
        (directory / f"{case.stem}.json").write_text(
            json.dumps(graded_entry(lens, case)), encoding="utf-8"
        )


def _case(stem: str, grading_lens: str, entry: dict) -> LensCase:
    task = entry["agents"][grading_lens].get("task")
    return LensCase(
        stem=stem,
        grading_lens=grading_lens,
        grading=grading_spec(grading_lens, entry),
        task=task if isinstance(task, str) and task.strip() else None,
    )


def _read_entry(expected_dir: Path, stem: str, index: dict) -> dict:
    path = expected_dir / f"{stem}.json"
    if stem not in index or not path.is_file():
        raise UsageError(
            f"unknown case {stem!r}: it needs both an evals/expected entry and a fixture"
        )
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise UsageError(
            f"malformed expected entry {path}: {error}. Fix the JSON."
        ) from error


def _grading_lens(stem: str, entry: dict, roster: Collection[str]) -> str:
    in_scope = sorted(name for name in entry.get("agents", {}) if name in roster)
    if not in_scope:
        raise UsageError(
            f"case {stem!r} has no block for a lens the selector can return, so no "
            "lens's constraints can grade it"
        )
    return in_scope[0]
