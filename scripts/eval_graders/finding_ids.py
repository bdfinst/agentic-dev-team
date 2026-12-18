"""The `finding_ids` grader: did the agent report each planted defect, and nothing much else?

For agents whose output is a verdict plus lists of findings with free-text fields
(the plan critics, `gherkin-quality-critic`, `spec-reviewer`), rather than the
`status`/`issues` shape the `verdict` grader reads. Each planted defect has a stable
ID and constraints; a finding matches the ID when it passes every constraint the
entry names: an output key in `fields`, a keyword from `anyOf`, every `allOf` entry,
and, if the entry names severities, a `severity` that is one of them. Keywords are
searched in `textFields` when given, else in every string of the finding.

Spec fields (one agent block of an `evals/expected` entry)::

    requiredFields     output keys the agent's contract requires; a missing or null
                       key fails the trial, so an empty object cannot pass, and so
                       does a required key that is also in `findingFields` but is
                       not a list
    statusField        output key holding the verdict (default "status")
    expectedStatus     required value of that key (omit when the agent has no verdict)
    findingFields      output keys holding finding lists; an entry is a key name or
                       {"field": key, "where": {item_key: [allowed values]}}
    expectedFindingIds [{"id", "anyOf": [keywords]?, "allOf": [keyword | [alternatives]]?,
                         "fields": [output keys]?, "textFields": [item keys]?,
                         "severityAnyOf": [...]?, "near": {...}?}]
                       A finding matches when it passes every constraint present:
                       `fields` limits it to findings from those output keys;
                       `textFields` limits the searched text to those item keys
                       (default: every string, which includes echo fields such as
                       `criterion`, `step` and `scenario` that repeat the plan); `anyOf` needs one
                       keyword; `allOf` needs every entry, an entry being one keyword or
                       a list of alternatives. An entry with no keyword in `anyOf` or `allOf` matches
                       nothing. `fields` and `textFields` scope a match; `anyOf` and `allOf`
                       are its keyword constraints. `near` says where the defect is, so a
                       keyword alone is not enough: {"names": [word or phrase]?,
                       "places": [{"file", "line", "within"?}]?, "within": n?}. A finding is
                       near when its text names one of `names` as a whole word or phrase,
                       case-insensitively, OR its `file` and integer `line` fall within `within`
                       lines of a place whose `file` ends the finding's path (or the reverse).
                       `within` is the entry's window (default 0, the exact line); a place's own
                       `within` replaces it, for a place whose neighbouring lines are other
                       answers, such as the lines of a spec's criteria. A finding passes `near`
                       through names OR places; it still needs the `anyOf`/`allOf` keywords.
                       The text searched for names is the same text the keywords are searched in.
    maxFindings        cap on the findings counted
    maxBySeverity      {severity: cap}
    ignoreSeverities   [severity]: findings of these severities are not counted by
                       `maxFindings`; any other severity, including one the output
                       contract does not name, is counted
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from ._common import check_status, mentions

# The keys an `expectedFindingIds` entry may carry; `eval_grade.py --check-corpus`
# rejects any other.
ENTRY_KEYS = frozenset(
    {"id", "anyOf", "allOf", "fields", "textFields", "severityAnyOf", "near"}
)


def grade_finding_ids(spec: dict, actual: dict) -> list[str]:
    """Return a list of check-failure strings; empty list == PASS."""
    fails = check_status(spec, actual)
    field_names = finding_field_names(spec)
    for field in spec.get("requiredFields", []):
        if actual.get(field) is None:
            fails.append(
                f"requiredFields: the output lacks the {field!r} field its contract requires"
            )
        elif field in field_names and not isinstance(actual[field], list):
            fails.append(f"requiredFields: {field!r} must be a list of findings")

    located = _collect(actual, spec.get("findingFields", []))
    findings = [finding for _field, finding in located]
    for expected in spec.get("expectedFindingIds", []):
        if not any(_matches(field, finding, expected) for field, finding in located):
            fails.append(
                f"expectedFindingIds: no finding matches {expected['id']!r} "
                f"({_describe(expected)})"
            )

    cap = spec.get("maxFindings")
    # A list, not a set: a malformed finding's severity may be unhashable.
    ignored = list(spec.get("ignoreSeverities", []))
    counted = [f for f in findings if f.get("severity") not in ignored]
    if cap is not None and len(counted) > cap:
        fails.append(f"maxFindings: expected at most {cap}, got {len(counted)}")
    for severity, severity_cap in spec.get("maxBySeverity", {}).items():
        count = sum(1 for finding in findings if finding.get("severity") == severity)
        if count > severity_cap:
            fails.append(
                f"maxBySeverity.{severity}: expected at most {severity_cap}, got {count}"
            )
    return fails


def matched_severity(spec: dict, actual: dict) -> str | None:
    """The severity of the finding that satisfied the spec's first expected ID.

    The finding is the first, in report order, that matches the entry. `None`
    when the spec expects no finding, nothing matches, or the match names no
    severity string.
    """
    located = _collect(actual, spec.get("findingFields", []))
    for expected in spec.get("expectedFindingIds", []):
        for field, finding in located:
            if _matches(field, finding, expected):
                severity = finding.get("severity")
                return severity if isinstance(severity, str) else None
    return None


def finding_field_names(spec: dict) -> set[str]:
    """The output keys a spec's `findingFields` names."""
    return {_field_and_filter(f)[0] for f in spec.get("findingFields", [])}


def _collect(actual: dict, finding_fields: list) -> list[tuple[str, dict]]:
    """Each finding paired with the output key it came from."""
    located: list[tuple[str, dict]] = []
    for field_spec in finding_fields:
        field, where = _field_and_filter(field_spec)
        items = actual.get(field)
        if not isinstance(items, list):
            continue
        for item in items:
            finding = item if isinstance(item, dict) else {"text": str(item)}
            if _passes_filter(finding, where):
                located.append((field, finding))
    return located


def _field_and_filter(field_spec) -> tuple[str, dict]:
    if isinstance(field_spec, str):
        return field_spec, {}
    return field_spec["field"], field_spec.get("where", {})


def _passes_filter(finding: dict, where: dict) -> bool:
    return all(finding.get(key) in allowed for key, allowed in where.items())


def _describe(expected: dict) -> str:
    """The constraints an entry names, for the miss message.

    The leading `keywords [...]` is the anyOf list, as before the scoping keys
    existed; the other constraints follow it only when the entry names them.
    """
    parts = [f"keywords {expected.get('anyOf', [])!r}"]
    parts.extend(
        f"{key} {expected[key]!r}"
        for key in ("allOf", "fields", "textFields", "near")
        if key in expected
    )
    return ", ".join(parts)


def _matches(field: str, finding: dict, expected: dict) -> bool:
    fields = expected.get("fields")
    if fields is not None and field not in fields:
        return False
    severities = expected.get("severityAnyOf")
    if severities is not None and finding.get("severity") not in severities:
        return False
    if not expected.get("anyOf") and not expected.get("allOf"):
        return False
    text_fields = expected.get("textFields")
    searched = (
        finding
        if text_fields is None
        else {k: finding[k] for k in text_fields if k in finding}
    )
    text = finding_text(searched)
    if expected.get("anyOf") and not any(
        mentions(text, keyword) for keyword in expected["anyOf"]
    ):
        return False
    if not all(mentions(text, keyword) for keyword in expected.get("allOf", [])):
        return False
    near = expected.get("near")
    return near is None or _is_near(finding, text, near)


def _is_near(finding: dict, text: str, near) -> bool:
    """True when the text names a site of `near` or the finding sits at one of its places."""
    if not isinstance(near, dict):
        return False
    names = near.get("names")
    if isinstance(names, list) and any(
        isinstance(name, str) and _mentions_whole(text, name) for name in names
    ):
        return True
    places = near.get("places")
    window = near.get("within", 0)
    return isinstance(places, list) and any(
        _at_place(finding, place, window) for place in places
    )


def _mentions_whole(text: str, name: str) -> bool:
    """Case-insensitive: `name` in `text`, not inside a longer word or number."""
    return bool(name) and name_pattern(name).search(text) is not None


def name_pattern(name: str) -> re.Pattern[str]:
    """The pattern `near` matches `name` with: a whole word or phrase, any case.

    A name that starts or ends with a word character must not touch another one,
    so `release(` and `.release` match a call and an attribute but `release` does
    not match inside `released`.
    """
    before = r"(?<!\w)" if name[0].isalnum() or name[0] == "_" else ""
    after = r"(?!\w)" if name[-1].isalnum() or name[-1] == "_" else ""
    return re.compile(before + re.escape(name) + after, re.IGNORECASE)


def _at_place(finding: dict, place, window) -> bool:
    """True when the finding's file and line fall within the place's window of it.

    A place's own `within` replaces the entry's, so one entry can hold a loose
    window around code and an exact one on a spec line.
    """
    if not isinstance(place, dict):
        return False
    window = place.get("within", window)
    if not _is_int(window):
        return False
    line, place_line = finding.get("line"), place.get("line")
    if not (_is_int(line) and _is_int(place_line)):
        return False
    return abs(line - place_line) <= window and _same_path_end(
        finding.get("file"), place.get("file")
    )


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _same_path_end(found, wanted) -> bool:
    """True when one path's components end the other's: `src/a.py` and `repo/src/a.py`."""
    if not (isinstance(found, str) and isinstance(wanted, str)):
        return False
    one, other = _components(found), _components(wanted)
    if not one or not other:
        return False
    shorter, longer = sorted((one, other), key=len)
    return longer[len(longer) - len(shorter) :] == shorter


def _components(path: str) -> list[str]:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    return [part for part in parts if part not in ("/", ".")]


def finding_text(value) -> str:
    """Every string inside `value`, joined: the text a keyword is looked for in."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(finding_text(item) for item in value.values())
    if isinstance(value, list):
        return " ".join(finding_text(item) for item in value)
    return ""
