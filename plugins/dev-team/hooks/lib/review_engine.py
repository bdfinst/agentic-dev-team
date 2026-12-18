"""Which review engine's dispatches satisfy the PR gate's lens roster.

The default engine is `/dev-team:code-review`: each roster lens needs its own
dispatch. `DEV_TEAM_REVIEW_ENGINE=vet` opts in to the companion `vet` plugin
(#2664), whose partition reviewers each apply many lenses' knowledge cards: a
lens with a vet card is then also covered by a dispatch of the vetter for that
card's partition.

A lens vet has no card for still needs its own dispatch, so switching engines
never leaves a roster lens unreviewed. `VET_LENS_PARTITIONS` mirrors vet's
cards; `tests/repo/test_vet_cards.py` pins the two together.

Stdlib-only.
"""

from __future__ import annotations

import os

ENGINE_ENV = "DEV_TEAM_REVIEW_ENGINE"
CODE_REVIEW = "code-review"
VET = "vet"

CHANGED_CODE_VETTER = "changed-code-vetter"
SYSTEM_VETTER = "system-vetter"

#: Each lens vet has a knowledge card for, and the vetter that applies it.
VET_LENS_PARTITIONS = {
    "a11y-review": CHANGED_CODE_VETTER,
    "arch-review": SYSTEM_VETTER,
    "component-architecture-review": CHANGED_CODE_VETTER,
    "concurrency-review": CHANGED_CODE_VETTER,
    "correctness-review": CHANGED_CODE_VETTER,
    "doc-review": SYSTEM_VETTER,
    "domain-review": SYSTEM_VETTER,
    "js-fp-review": CHANGED_CODE_VETTER,
    "naming-review": CHANGED_CODE_VETTER,
    "performance-review": CHANGED_CODE_VETTER,
    "security-review": CHANGED_CODE_VETTER,
    "spec-compliance-review": CHANGED_CODE_VETTER,
    "structure-review": CHANGED_CODE_VETTER,
    "test-review": CHANGED_CODE_VETTER,
    "test-smell-review": CHANGED_CODE_VETTER,
}


def current_engine(environ=None) -> str:
    """`VET` when `DEV_TEAM_REVIEW_ENGINE` is `vet` (case and surrounding
    space ignored), else `CODE_REVIEW`."""
    value = (os.environ if environ is None else environ).get(ENGINE_ENV, "")
    return VET if value.strip().lower() == VET else CODE_REVIEW


def covering_agents(lens: str, engine: str) -> frozenset[str]:
    """The dispatched agent names that cover `lens` under `engine`."""
    vetter = VET_LENS_PARTITIONS.get(lens) if engine == VET else None
    return frozenset({lens, vetter} if vetter else {lens})
