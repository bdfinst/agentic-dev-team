"""The artifact builder the lens tests use writes the same keys the harness writes."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import lens_artifacts
import pytest
from lens_artifacts import LENS
from lens_run import run_lens, stubbed


def key_sets(artifact: dict) -> dict[str, set[str]]:
    """The keys of the artifact, of its first arm, fixture, trial and totals, and of its lens block."""
    arm = artifact["arms"][0]
    fixture = arm["fixtures"][0]
    return {
        "artifact": set(artifact),
        "arm": set(arm),
        "totals": set(arm["totals"]),
        "fixture": set(fixture),
        "trial": set(fixture["trials"][0]),
        "lens block": set(artifact[lens_artifacts.META_KEY]),
    }


def test_a_built_artifact_has_the_keys_a_harness_written_one_has(lens_world):
    deps, _calls = stubbed(lens_world)
    assert run_lens(lens_world, deps, "--lens", LENS) == 0
    built = lens_artifacts.corpus_run(LENS, caught={}, findings=2, clean=1)

    assert key_sets(built) == key_sets(lens_world.written())


def test_correctness_review_cannot_be_given_a_catch_of_its_own():
    with pytest.raises(ValueError, match="B-correctness"):
        lens_artifacts.corpus_run(
            "correctness-review", caught={"correctness-review": {0}}
        )
