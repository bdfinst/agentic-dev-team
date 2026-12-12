"""plugins/dev-team/scripts/lib/tier_signals/verify_signals.py — verification signals.

Both signals return a `floor` on the verifier base: the verifier dispatch is
never lower than the tier the signal names.

`refuted` reads `verdict.json`: `{"verdict": <CONFIRMED|PLAUSIBLE|REFUTED>,
"tier": <verifier tier>, "final": <bool>}`. A REFUTED verdict that is not final
gets a second check one tier above the verifier. The second check's verdict is
written with `"final": true`, so `refuted` never fires on it again.

`disagreement` reads `outputs/<n>.json`: `{"tier": <reviewer tier>, "issues":
[...]}`, one file per reviewer. It fires when the reviewers' sets of
(finding signature, severity) differ; the verifier runs one tier above the
highest reviewer.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import tier_ladder
from tier_signals import contract

_REVIEW_SCRIPTS = (
    Path(__file__).resolve().parents[3] / "skills" / "code-review" / "scripts"
)
if str(_REVIEW_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_REVIEW_SCRIPTS))

import finding_signature
from verdicts import VERDICT_REFUTED

VERDICT_FILE = "verdict.json"
OUTPUTS_DIR = "outputs"
REFUTED_ID = "refuted"
DISAGREEMENT_ID = "disagreement"


def _read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def refuted(ctx: contract.Ctx) -> contract.Result | None:
    """A first REFUTED verdict gets a second check one tier above its verifier."""
    verdict = _read_json(ctx.evidence_dir / VERDICT_FILE)
    if not isinstance(verdict, dict):
        return None
    tier = verdict.get("tier")
    if (
        verdict.get("verdict") != VERDICT_REFUTED
        or verdict.get("final") is True
        or tier not in tier_ladder.LADDER
    ):
        return None
    return contract.Result(
        REFUTED_ID,
        contract.KIND_FLOOR,
        contract.BASE_VERIFIER,
        tier_ladder.raise_one(tier),
        f"{tier} verifier refuted the finding",
    )


def final_verdict(first: dict, second: dict | None = None) -> str:
    """The verdict that stands: the second check's when one ran, else the first's."""
    return str((second or first)["verdict"])


def _reviewer_view(path: Path) -> tuple[str, frozenset] | None:
    output = _read_json(path)
    if not isinstance(output, dict) or output.get("tier") not in tier_ladder.LADDER:
        return None
    issues = output.get("issues")
    if not isinstance(issues, list):
        return None
    pairs = frozenset(
        (finding_signature.signature(issue), str(issue.get("severity")))
        for issue in issues
        if isinstance(issue, dict)
    )
    return output["tier"], pairs


def disagreement(ctx: contract.Ctx) -> contract.Result | None:
    """Reviewers differ on a finding's presence or severity: verify one tier above the highest."""
    views = [
        view
        for path in sorted((ctx.evidence_dir / OUTPUTS_DIR).glob("*.json"))
        if (view := _reviewer_view(path)) is not None
    ]
    if len(views) < 2 or len({pairs for _, pairs in views}) == 1:
        return None
    highest = max((tier for tier, _ in views), key=tier_ladder.LADDER.index)
    return contract.Result(
        DISAGREEMENT_ID,
        contract.KIND_FLOOR,
        contract.BASE_VERIFIER,
        tier_ladder.raise_one(highest),
        f"{len(views)} reviewers disagree; highest reviewer tier {highest}",
    )


SIGNALS = [refuted, disagreement]
