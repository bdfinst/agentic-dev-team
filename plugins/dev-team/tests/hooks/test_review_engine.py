"""Which dispatches cover a roster lens under each review engine."""

from __future__ import annotations

import sys

from _repo_root import REPO_ROOT

_LIB_DIR = REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

import review_engine  # type: ignore[import-not-found]
from review_roster_coverage import missing_lenses  # type: ignore[import-not-found]

ROSTER = ["correctness-review", "arch-review", "sql-review"]


def test_engine_is_vet_only_when_opted_in():
    assert review_engine.current_engine({}) == review_engine.CODE_REVIEW
    assert review_engine.current_engine({"DEV_TEAM_REVIEW_ENGINE": " Vet "}) == "vet"
    assert review_engine.current_engine({"DEV_TEAM_REVIEW_ENGINE": "vets"}) == (
        review_engine.CODE_REVIEW
    )


def test_vetters_cover_their_partitions_lenses_under_vet():
    dispatched = {"changed-code-vetter", "system-vetter"}
    assert missing_lenses(ROSTER, dispatched, engine="vet") == ["sql-review"]


def test_a_vetter_covers_only_its_own_partition():
    assert missing_lenses(ROSTER, {"changed-code-vetter"}, engine="vet") == [
        "arch-review",
        "sql-review",
    ]


def test_vetters_cover_nothing_under_code_review():
    dispatched = {"changed-code-vetter", "system-vetter"}
    assert missing_lenses(ROSTER, dispatched, engine="code-review") == ROSTER


def test_a_lens_dispatch_still_counts_under_vet():
    dispatched = {"changed-code-vetter", "system-vetter", "sql-review"}
    assert missing_lenses(ROSTER, dispatched, engine="vet") == []
