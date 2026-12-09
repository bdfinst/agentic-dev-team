"""Shape the built run artifact into a lens-validation artifact.

The harness builds one artifact per run from the arms that ran. A lens run adds
what its readers need to tell the run apart: the lens, its cases and trial
count, under `lens_validation`. When the lens is `correctness-review` it is
B-correctness, which ran once; the artifact lists it again under the lens's own
label with `same_as` naming the arm that ran, so a reader that looks up the lens
arm finds the trials that count for it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from model_effort.artifact import TrialRecord, merge_resumed, read_artifact
from model_effort.errors import UsageError

from .arms import CORRECTNESS_LABEL
from .planning import LensPlan

META_KEY = "lens_validation"
SAME_AS_KEY = "same_as"
_UNREADABLE_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


class IncompleteRunError(ValueError):
    """The run ended before every planned trial ran, so its results are not final."""


@dataclass(frozen=True)
class LensRun:
    """What a finished lens run says about one lens.

    `own_cases` are the lens's own cases, finding and clean; `clean_cases` are the
    ones among them that expect no finding. `trials` are every trial of every
    arm, replaced harness errors included. A lens that is B-correctness has its
    own trials under its own label as well.
    """

    run_id: str
    lens: str
    own_cases: frozenset[str]
    clean_cases: frozenset[str]
    trials: tuple[TrialRecord, ...]


def read_lens_run(raw: Mapping) -> LensRun:
    """Read a lens run from a built artifact.

    Raises:
        IncompleteRunError: the run is marked incomplete.
        ArtifactSchemaError: the artifact has another schema version.
        KeyError: the artifact lacks a key a reader needs, among them `lens_validation`.
    """
    run = read_artifact(raw)
    if run.incomplete:
        raise IncompleteRunError(f"run {run.run_id} is incomplete")
    meta = raw[META_KEY]
    own_cases = frozenset(meta["lens_cases"])
    return LensRun(
        run_id=run.run_id,
        lens=meta["lens"],
        own_cases=own_cases,
        clean_cases=run.clean_cases & own_cases,
        trials=run.trials,
    )


def artifact_paths(runs: Path) -> list[Path]:
    """The artifacts `runs` names: the `*.json` files of a directory, or the paths a manifest lists.

    A manifest has one artifact path per line, relative to the manifest's own
    directory; blank lines and lines starting with `#` are skipped.

    Raises:
        UsageError: `runs` does not exist, names no artifact, or a manifest names
            a file that does not exist.
    """
    if runs.is_dir():
        paths = sorted(runs.glob("*.json"))
    elif runs.is_file():
        paths = _manifest_paths(runs)
    else:
        raise UsageError(f"{runs} is not a directory of artifacts or a manifest file")
    if not paths:
        raise UsageError(f"{runs} names no run artifact")
    return paths


def _manifest_paths(manifest: Path) -> list[Path]:
    try:
        lines = manifest.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"cannot read manifest {manifest}: {error}") from error
    paths = [
        manifest.parent / line.strip()
        for line in lines
        if line.strip() and not line.lstrip().startswith("#")
    ]
    for path in paths:
        if not path.is_file():
            raise UsageError(f"manifest {manifest} names {path}, which is not a file")
    return paths


def load_lens_run(path: Path) -> LensRun:
    """Read the lens run in the artifact file at `path`.

    Raises:
        UsageError: the file cannot be read, is not valid JSON or a lens-validation
            artifact of this schema, or its run is incomplete. The message names `path`.
    """
    try:
        return read_lens_run(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as error:
        raise UsageError(f"cannot read {path}: invalid JSON ({error})") from error
    except IncompleteRunError as error:
        raise UsageError(
            f"cannot use {path}: {error}. Finish it with --resume, or leave it out"
        ) from error
    except _UNREADABLE_ERRORS as error:
        raise UsageError(
            f"cannot read {path}: not a lens-validation artifact "
            f"({type(error).__name__}: {error})"
        ) from error


def shape_artifact(
    data: dict, lens_plan: LensPlan, previous_artifact: dict | None = None
) -> dict:
    """The artifact to write for `lens_plan`, from the dict the harness built.

    `previous_artifact` is the artifact a resumed run finishes, without its
    same-arm view; it is joined with `data` first.
    """
    if previous_artifact is not None:
        plan = lens_plan.plan
        data = merge_resumed(
            previous_artifact, data, plan.grading, plan.planned_pairs()
        )
    shaped = {
        **data,
        META_KEY: {
            "lens": lens_plan.lens,
            "trials_per_case": lens_plan.trials.count,
            "cases": list(lens_plan.cases.stems),
            "lens_cases": sorted(lens_plan.cases.own_stems),
            "grading_lenses": {
                case.stem: case.grading_lens for case in lens_plan.cases.entries
            },
            "unconvertible_cases": [
                {"stem": case.stem, "reason": case.reason}
                for case in lens_plan.cases.unconvertible
            ],
        },
    }
    if lens_plan.lens_is_correctness_baseline:
        shaped["arms"] = [*data["arms"], _lens_view(data["arms"], lens_plan)]
    return shaped


def _lens_view(arms: list[dict], lens_plan: LensPlan) -> dict:
    """B-correctness's trials on the lens's own cases, under the lens's label.

    Its totals cover every case B-correctness ran, so the view carries none.
    """
    baseline = next(arm for arm in arms if arm["label"] == CORRECTNESS_LABEL)
    return {
        **baseline,
        "label": lens_plan.lens,
        SAME_AS_KEY: CORRECTNESS_LABEL,
        "estimated_cost_usd": None,
        "estimated_judge_cost_usd": None,
        "totals": None,
        "fixtures": [
            {
                **fixture,
                "trials": [
                    {**trial, "arm": lens_plan.lens} for trial in fixture["trials"]
                ],
            }
            for fixture in baseline["fixtures"]
            if fixture["stem"] in lens_plan.cases.own_stems
        ],
    }
