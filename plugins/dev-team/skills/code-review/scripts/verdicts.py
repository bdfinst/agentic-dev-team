"""Verdict and reason words shared by the ``/code-review --deep`` refute pass.

A leaf module: it imports nothing, so ``finding_signature.py``,
``validate_verdict.py``, and ``refute_pass.py`` can all import it without a
cycle.
"""

VERDICT_CONFIRMED = "CONFIRMED"
VERDICT_PLAUSIBLE = "PLAUSIBLE"
VERDICT_REFUTED = "REFUTED"

#: Set by ``refute_pass.py`` on an issue whose verifier gave no valid output.
#: A verifier never returns it.
VERDICT_UNVERIFIED = "UNVERIFIED"

#: Verdict values a verifier may return.
VERDICTS = (VERDICT_CONFIRMED, VERDICT_PLAUSIBLE, VERDICT_REFUTED)

#: The one reason word that starts each ``validate_verdict`` ``error``.
REASON_EMPTY = "empty"
REASON_JSON = "json"
REASON_VERDICT = "verdict"
REASON_EVIDENCE = "evidence"
REASON_FAILURE_SCENARIO = "failureScenario"
REASON_QUOTE = "quote"
REASON_UNREADABLE = "unreadable"
