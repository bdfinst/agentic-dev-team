"""Adapt a `gherkin-quality-critic`'s native output into findings; pure, no I/O.

The critic keeps its own contract: `gaps` and `balance_issues`, each a list of
`{feature_file, title, rationale}`. Every item becomes a `gap` finding that
cites its scenario title from the first source holding it, in the critic's
order: gaps first, then balance issues. Every content field is empty and
`needs_completion` is set; consolidation writes the content, and the render
step checks it in full. An item whose title no source holds is a rejection.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

import finding_schema as fs

NATIVE_KEYS = ("gaps", "balance_issues")
TITLE_NOT_FOUND = "scenario title not found in any source"
NOT_AN_OBJECT = "gherkin finding must be a JSON object"


class Adapted(NamedTuple):
    """Adapted findings, and each rejected item with the reason as `(raw, reason)`.

    `raw` has the `issue` and `citations` shape `finding_schema.rejected_entry`
    reads, so a caller can list the item under Rejected findings. A non-object
    item is rejected with an empty `raw`.
    """

    findings: list[dict[str, Any]]
    rejected: list[tuple[dict[str, Any], str]]


def is_native_output(output: Any) -> bool:
    """Return whether `output` is a critic's native output.

    It is a JSON object with a `gaps` or `balance_issues` list, every one it
    has a list, and neither a `findings` list nor a skip envelope.
    """
    if not isinstance(output, dict) or "findings" in output or "skipped" in output:
        return False
    present = [key for key in NATIVE_KEYS if key in output]
    return bool(present) and all(isinstance(output[key], list) for key in present)


def _raw(item: dict[str, Any]) -> dict[str, Any]:
    """Describe an item in the shape `rejected_entry` reads."""
    return {"issue": item.get("rationale"), "citations": [{"quote": item.get("title")}]}


def _adapt_item(
    item: Any, sources: Mapping[str, str]
) -> tuple[dict[str, Any] | None, tuple[dict[str, Any], str] | None]:
    if not isinstance(item, dict):
        return None, ({}, NOT_AN_OBJECT)
    title = item.get("title")
    span = fs.locate_quote(title, sources)
    if span is None:
        return None, (_raw(item), TITLE_NOT_FOUND)
    finding = {
        "category": fs.GAP,
        "citations": [{"source": span.source, "quote": title}],
        **fs.empty_content(),
        "needs_completion": True,
    }
    return finding, None


def adapt(native_output: Any, sources: Mapping[str, str]) -> Adapted:
    """Adapt a native output against the normalized `sources`.

    `native_output` must satisfy `is_native_output`.
    """
    adapted = Adapted([], [])
    for key in NATIVE_KEYS:
        for item in native_output.get(key, []):
            finding, rejection = _adapt_item(item, sources)
            if finding is not None:
                adapted.findings.append(finding)
            if rejection is not None:
                adapted.rejected.append(rejection)
    return adapted
