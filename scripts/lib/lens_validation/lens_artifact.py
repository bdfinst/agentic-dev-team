"""Shape the built run artifact into a lens-validation artifact.

The harness builds one artifact per run from the arms that ran. A lens run adds
what its readers need to tell the run apart: the lens, its cases and trial
count, under `lens_validation`. When the lens is `correctness-review` it is
B-correctness, which ran once; the artifact lists it again under the lens's own
label with `same_as` naming the arm that ran, so a reader that looks up the lens
arm finds the trials that count for it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from model_effort.artifact_merge import merge_resumed
from model_effort.errors import UsageError

from .labels import CORRECTNESS_LABEL

if TYPE_CHECKING:
    from .planning import LensPlan

META_KEY = "lens_validation"
LENS_KEY = "lens"
LENS_CASES_KEY = "lens_cases"
CASES_KEY = "cases"
TRIALS_PER_CASE_KEY = "trials_per_case"
GRADING_LENSES_KEY = "grading_lenses"
UNCONVERTIBLE_KEY = "unconvertible_cases"
SAME_AS_KEY = "same_as"
# What reading an artifact file raises for a file that is not a readable lens-validation
# artifact. A TypeError or AttributeError is a bug in a reader, so it is not among them.
UNREADABLE_ERRORS = (OSError, ValueError, KeyError)


@dataclass(frozen=True)
class LensMeta:
    """What the `lens_validation` block of an artifact records of the run, type-checked.

    `case_ids` are every case the run covered and `own_case_ids` the lens's own
    among them. `grading_lenses` names, for each case, the lens whose block grades it.
    """

    lens: str
    trials_per_case: int
    case_ids: tuple[str, ...]
    own_case_ids: tuple[str, ...]
    grading_lenses: Mapping[str, str]


def read_meta(raw: object) -> LensMeta:
    """The `lens_validation` block of the artifact `raw`, once its types are checked.

    `arms` must be a list of objects too, since every reader walks it.

    Raises:
        UsageError: `raw` is not a lens-validation artifact, or a field of its
            `lens_validation` block is missing or of the wrong type. The message
            names the field.
    """
    if not isinstance(raw, Mapping):
        raise UsageError("not a lens-validation artifact: expected a JSON object")
    meta = raw.get(META_KEY)
    if not isinstance(meta, Mapping):
        raise UsageError(
            f"not a lens-validation artifact: {META_KEY!r} is missing or not an object"
        )
    arms = raw.get("arms")
    if not isinstance(arms, list) or not all(isinstance(arm, Mapping) for arm in arms):
        raise UsageError(
            "not a lens-validation artifact: 'arms' is not a list of objects"
        )
    return LensMeta(
        lens=_string(meta, LENS_KEY),
        trials_per_case=_positive_int(meta, TRIALS_PER_CASE_KEY),
        case_ids=_strings(meta, CASES_KEY),
        own_case_ids=_strings(meta, LENS_CASES_KEY),
        grading_lenses=_string_map(meta, GRADING_LENSES_KEY),
    )


def _field(meta: Mapping, key: str) -> object:
    if key not in meta:
        raise UsageError(f"{META_KEY}.{key} is missing")
    return meta[key]


def _string(meta: Mapping, key: str) -> str:
    value = _field(meta, key)
    if not isinstance(value, str):
        raise UsageError(f"{META_KEY}.{key} must be a string, got {value!r}")
    return value


def _positive_int(meta: Mapping, key: str) -> int:
    value = _field(meta, key)
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise UsageError(f"{META_KEY}.{key} must be a positive integer, got {value!r}")
    return value


def _strings(meta: Mapping, key: str) -> tuple[str, ...]:
    value = _field(meta, key)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UsageError(f"{META_KEY}.{key} must be a list of strings, got {value!r}")
    return tuple(value)


def _string_map(meta: Mapping, key: str) -> dict[str, str]:
    value = _field(meta, key)
    if not isinstance(value, Mapping) or not all(
        isinstance(name, str) and isinstance(item, str) for name, item in value.items()
    ):
        raise UsageError(
            f"{META_KEY}.{key} must map case names to lens names, got {value!r}"
        )
    return dict(value)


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
            LENS_KEY: lens_plan.lens,
            TRIALS_PER_CASE_KEY: lens_plan.trials.count,
            CASES_KEY: list(lens_plan.cases.case_ids),
            LENS_CASES_KEY: sorted(lens_plan.cases.own_case_ids),
            GRADING_LENSES_KEY: {
                case.case_id: case.grading_lens for case in lens_plan.cases.entries
            },
            UNCONVERTIBLE_KEY: [
                {"stem": case.case_id, "reason": case.reason}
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
            if fixture["stem"] in lens_plan.cases.own_case_ids
        ],
    }
