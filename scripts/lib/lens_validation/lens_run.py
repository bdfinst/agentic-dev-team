"""Read lens-validation run artifacts back: the lens run one artifact records, and the files that hold them."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from model_effort.artifact_read import TrialRecord, read_artifact
from model_effort.errors import UsageError

from .lens_artifact import UNREADABLE_ERRORS, read_meta


class IncompleteRunError(ValueError):
    """The run ended before every planned trial ran, so its results are not final."""


@dataclass(frozen=True)
class LensRun:
    """What a finished lens run says about one lens.

    `own_case_ids` are the lens's own cases, finding and clean; `clean_case_ids` are the
    ones among them that expect no finding. `trials` are every trial of every
    arm, replaced harness errors included. A lens that is B-correctness has its
    own trials under its own label as well.
    """

    run_id: str
    lens: str
    own_case_ids: frozenset[str]
    clean_case_ids: frozenset[str]
    trials: tuple[TrialRecord, ...]
    trials_per_case: int


def read_lens_run(raw: Mapping) -> LensRun:
    """Read a lens run from a built artifact.

    Raises:
        UsageError: the artifact is not a lens-validation artifact: its
            `lens_validation` block is missing or has a field of the wrong type.
        IncompleteRunError: the run is marked incomplete.
        ArtifactSchemaError: the artifact has another schema version.
        KeyError: the artifact lacks a key a reader needs.
    """
    meta = read_meta(raw)
    run = read_artifact(raw)
    if run.incomplete:
        raise IncompleteRunError(f"run {run.run_id} is incomplete")
    own_case_ids = frozenset(meta.own_case_ids)
    return LensRun(
        run_id=run.run_id,
        lens=meta.lens,
        own_case_ids=own_case_ids,
        clean_case_ids=run.clean_cases & own_case_ids,
        trials=run.trials,
        trials_per_case=meta.trials_per_case,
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
        UsageError: the file cannot be read, is an empty placeholder, is not valid
            JSON or a lens-validation artifact of this schema, or its run is
            incomplete. The message names `path`.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"cannot read {path}: {error}") from error
    if not text:
        raise UsageError(
            f"cannot use {path}: it is an empty placeholder, the file reserved for a "
            "run that has not written a trial yet. Finish that run with --resume, "
            "or leave it out"
        )
    try:
        return read_lens_run(json.loads(text))
    except json.JSONDecodeError as error:
        raise UsageError(f"cannot read {path}: invalid JSON ({error})") from error
    except IncompleteRunError as error:
        raise UsageError(
            f"cannot use {path}: {error}. Finish it with --resume, or leave it out"
        ) from error
    except UsageError as error:
        raise UsageError(f"cannot read {path}: {error}") from error
    except UNREADABLE_ERRORS as error:
        raise UsageError(
            f"cannot read {path}: not a lens-validation artifact "
            f"({type(error).__name__}: {error})"
        ) from error
