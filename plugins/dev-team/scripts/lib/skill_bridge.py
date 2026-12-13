"""plugins/dev-team/scripts/lib/skill_bridge.py — the one bridge from the tier
signals to the scripts that skills own.

`scripts/lib` code does not normally import from a skill. The tier signals need
three things only a skill's script computes: the mutation score of a Stryker
report (`skills/mutation-testing/scripts/mutation_report.py`), a finding's
identity (`skills/code-review/scripts/finding_signature.py`), and the REFUTED
verdict name (`skills/code-review/scripts/verdicts.py`).

The allowed edge is `scripts/lib` -> `skills/*/scripts`, and this module is the
only place that takes it. It puts the two skill script directories on
`sys.path` once, imports the named modules, and exposes thin wrappers over the
specific functions used, so a signal never touches a skill module directly. When
a skill script changes a name or a shape the bridge reads, the failure is here,
in `tests/scripts/test_skill_bridge.py`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

_SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
for _skill in ("mutation-testing", "code-review"):
    _scripts = str(_SKILLS_DIR / _skill / "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)

import finding_signature as _finding_signature
import mutation_report as _mutation_report
import verdicts as _verdicts

VERDICT_REFUTED: str = _verdicts.VERDICT_REFUTED


@dataclass(frozen=True)
class MutationScore:
    """How many mutants a report scored, and the score it reports (a percent)."""

    scored_mutants: int
    reported_score: float


def load_mutation_report(path: Path) -> dict:
    """The parsed report at `path`, or `{}` when it is absent, empty, or not a
    JSON object."""
    return _mutation_report.load_report(path)


def mutation_score(report: dict) -> MutationScore:
    summary = _mutation_report.score_data(report)
    scored = summary.killed + summary.survived + summary.timeout + summary.no_coverage
    return MutationScore(scored, summary.reported_score)


def finding_signature(finding: dict) -> str:
    """The stable identity of a finding; its line number is not part of it."""
    return _finding_signature.signature(finding)
