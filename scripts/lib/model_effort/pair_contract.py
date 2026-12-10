"""The shapes the live eval gate's scripts share: pair key, plan file, harness-error record.

`eval_cache.py` writes the plan, `eval_live_gate.py` reads it and writes harness-error
records, and `eval_grade.py` reads those records back. Each shape is defined here once.
Stdlib only, so `eval_grade.py` can import it without the rest of the harness.
"""

from __future__ import annotations

import json
from pathlib import Path

PAIR_SEPARATOR = "::"
# The expected-JSON blocks the replay cache and live gate dispatch, and the actuals
# blocks that mirror them. (`integration` pairs are graded but never dispatched.)
AGENTS_BLOCK = "agents"
SKILLS_BLOCK = "skills"
BLOCKS = (AGENTS_BLOCK, SKILLS_BLOCK)
PLAN_HITS_KEY = "hits"
PLAN_MISSES_KEY = "misses"
PLAN_FINGERPRINTS_KEY = "fingerprints"

# The actuals entry that says a pair produced no output, instead of the agent's JSON.
HARNESS_ERROR_KEY = "harness_error"
CLASS_TIMEOUT = "timeout"
CLASS_DISPATCH_ERROR = "dispatch_error"
CLASS_PARSE_FAILURE = "parse_failure"
# The classes a dispatcher may record. `no_output` (nothing recorded for the pair)
# and `unknown` (a record naming any other class) are assigned by the grader.
RECORDABLE_ERROR_CLASSES = (CLASS_DISPATCH_ERROR, CLASS_TIMEOUT, CLASS_PARSE_FAILURE)
NO_OUTPUT_ERROR_CLASS = "no_output"
UNKNOWN_ERROR_CLASS = "unknown"


class PlanError(ValueError):
    """The plan file is unreadable or not the shape `build_plan` writes."""


def pair_key(stem: str, name: str) -> str:
    """The `<stem>::<name>` label every report and plan file uses."""
    return f"{stem}{PAIR_SEPARATOR}{name}"


def split_pair_key(key: str) -> tuple[str, str]:
    """The (stem, name) of a pair key; the name keeps any later separator."""
    stem, _, name = key.partition(PAIR_SEPARATOR)
    return stem, name


def pair_name(key: str) -> str:
    """The name part of a pair key, or the whole key when it has no separator."""
    return split_pair_key(key)[1] if PAIR_SEPARATOR in key else key


def build_plan(hits, misses, fingerprints: dict) -> dict:
    """The plan `eval_cache.py --plan` writes: sorted pair keys and each pair's fingerprint."""
    return {
        PLAN_HITS_KEY: sorted(hits),
        PLAN_MISSES_KEY: sorted(misses),
        PLAN_FINGERPRINTS_KEY: fingerprints,
    }


def load_plan_misses(plan_path: Path) -> set:
    """The pair keys the plan says need dispatch.

    Raises:
        PlanError: the plan is unreadable, not JSON, or not an object with a `misses`
            list of strings.
    """
    try:
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        misses = plan[PLAN_MISSES_KEY]
        if not isinstance(misses, list) or not all(isinstance(m, str) for m in misses):
            raise TypeError("misses is not a list of pair keys")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PlanError(f"cannot read plan {plan_path}: {error}") from error
    return set(misses)


def harness_error_record(error_class: str, detail: str | None) -> dict:
    """The actuals entry for a pair that produced no output."""
    return {HARNESS_ERROR_KEY: {"class": error_class, "detail": detail or ""}}


def parse_harness_error(got) -> tuple[str, str] | None:
    """The (class, detail) of a harness-error record, or None for real output.

    A class outside RECORDABLE_ERROR_CLASSES is reported as `unknown`, never
    dropped: a record that says the dispatch failed is a failure to grade.
    """
    if not isinstance(got, dict) or HARNESS_ERROR_KEY not in got:
        return None
    record = got[HARNESS_ERROR_KEY]
    if not isinstance(record, dict):
        return UNKNOWN_ERROR_CLASS, ""
    error_class = record.get("class")
    if error_class not in RECORDABLE_ERROR_CLASSES:
        error_class = UNKNOWN_ERROR_CLASS
    # One line: the detail is model-written, and a newline in it could forge a
    # `harness_errors=` count line or a workflow command in the log.
    return error_class, " ".join(str(record.get("detail") or "").split())
