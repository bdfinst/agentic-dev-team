"""A reference evaluator for the diffs in `references/rest/diff-tests.md`.

It compares two JSON OpenAPI documents, the baseline and the spec under test,
with the stdlib alone. Each documented breaking class is one check. The tests
use the evaluator two ways: to show that each class fails its seeded-bad spec and
that an additive change passes, and as the oracle that the documented diff
command must agree with when the real tool runs.

A check reads the two documents after it follows each local `$ref`. It compares
the schemas of request bodies and of response bodies, and reports a change at the
place where the spec defines the schema.

The consumer diff compares the consumer's pinned spec with the latest spec. It
keeps the operation and parameter removals that the client's call list uses.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from contract_testing_lint_evaluator import HTTP_METHODS, pointer, resolve_ref

ADDITIVE_CLASS = "additive"
REQUEST, RESPONSE = "request", "response"


class Change(NamedTuple):
    klass: str
    location: str
    name: str
    problem: str
    hint: str

    def render(self) -> str:
        if not self.hint:
            return f"{self.klass} {self.location} {self.problem}"
        return f"{self.klass} {self.location} {self.problem} Fix: {self.hint}"


class Report(NamedTuple):
    breaking: list[Change]
    additive: list[Change]

    @property
    def passes(self) -> bool:
        return not self.breaking

    def lines(self) -> list[str]:
        return [change.render() for change in (*self.breaking, *self.additive)]


Path = tuple[str, ...]


def _render(value: Any) -> str:
    """A JSON value as the diff prints it: a string bare, any other value as JSON."""
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True)


def _operations(doc: dict) -> dict[tuple[str, str], tuple[dict, Path]]:
    """`(METHOD, url)` to the operation and its path, for each operation."""
    found = {}
    for url, item in doc.get("paths", {}).items():
        for method in HTTP_METHODS:
            if method in item:
                found[(method.upper(), url)] = (item[method], ("paths", url, method))
    return found


def _shared_operations(baseline: dict, spec: dict) -> Iterator[tuple[dict, dict, Path]]:
    """The operations in both documents: each side's operation and its path."""
    old, new = _operations(baseline), _operations(spec)
    for key in sorted(old.keys() & new.keys()):
        (b_op, _), (s_op, path) = old[key], new[key]
        yield b_op, s_op, path


def _media_schemas(doc: dict, holder: Any, path: Path) -> dict[str, tuple[Any, Path]]:
    holder, path = resolve_ref(doc, holder, path)
    return {
        media_type: (media["schema"], (*path, "content", media_type, "schema"))
        for media_type, media in holder.get("content", {}).items()
        if "schema" in media
    }


def _body_roots(
    baseline: dict, spec: dict, role: str
) -> Iterator[tuple[tuple[Any, Path], tuple[Any, Path]]]:
    """Pairs of the baseline and spec body schemas that match by operation,
    status (for a response), and media type."""
    for b_op, s_op, op_path in _shared_operations(baseline, spec):
        if role == REQUEST:
            holders = [
                ("requestBody", b_op.get("requestBody"), s_op.get("requestBody"))
            ]
        else:
            b_responses, s_responses = (
                b_op.get("responses", {}),
                s_op.get("responses", {}),
            )
            holders = [
                (f"responses/{status}", b_responses[status], s_responses[status])
                for status in sorted(b_responses.keys() & s_responses.keys())
            ]
        for key, b_holder, s_holder in holders:
            if b_holder is None or s_holder is None:
                continue
            key_path = (*op_path, *key.split("/"))
            b_media = _media_schemas(baseline, b_holder, key_path)
            s_media = _media_schemas(spec, s_holder, key_path)
            for media_type in sorted(b_media.keys() & s_media.keys()):
                yield b_media[media_type], s_media[media_type]


class SchemaPair(NamedTuple):
    """A baseline schema and the spec schema that matches it.

    `name` is the property the pair sits under, or the property that holds the
    array when the pair is an `items` schema. It is `None` for a body root."""

    name: str | None
    old: dict
    new: dict
    location: str
    old_location: str


def _schema_pairs(baseline: dict, spec: dict, role: str) -> Iterator[SchemaPair]:
    seen: set[tuple[str | None, str, str]] = set()

    def walk(name, old, new) -> Iterator[SchemaPair]:
        (b_node, b_path), (s_node, s_path) = old, new
        b_node, b_path = resolve_ref(baseline, b_node, b_path)
        s_node, s_path = resolve_ref(spec, s_node, s_path)
        key = (name, pointer(*b_path), pointer(*s_path))
        if key in seen or not isinstance(b_node, dict) or not isinstance(s_node, dict):
            return
        seen.add(key)
        yield SchemaPair(name, b_node, s_node, pointer(*s_path), pointer(*b_path))
        b_props, s_props = b_node.get("properties", {}), s_node.get("properties", {})
        for prop in sorted(b_props.keys() & s_props.keys()):
            yield from walk(
                prop,
                (b_props[prop], (*b_path, "properties", prop)),
                (s_props[prop], (*s_path, "properties", prop)),
            )
        if "items" in b_node and "items" in s_node:
            yield from walk(
                name,
                (b_node["items"], (*b_path, "items")),
                (s_node["items"], (*s_path, "items")),
            )

    for old, new in _body_roots(baseline, spec, role):
        yield from walk(None, old, new)


def _both_roles(baseline: dict, spec: dict) -> Iterator[SchemaPair]:
    for role in (REQUEST, RESPONSE):
        yield from _schema_pairs(baseline, spec, role)


def _unique(changes: Iterator[Change]) -> list[Change]:
    """Each change once, in order. A schema that two operations share gives one."""
    seen: set[tuple[str, str, str]] = set()
    unique = []
    for change in changes:
        key = (change.klass, change.location, change.name)
        if key not in seen:
            seen.add(key)
            unique.append(change)
    return unique


def field_removed(baseline: dict, spec: dict) -> list[Change]:
    return _unique(
        Change(
            "field-removed",
            pair.old_location,
            field,
            f"Field `{field}` was removed.",
            f"restore {field}, or publish the removal as a new API version.",
        )
        for pair in _both_roles(baseline, spec)
        for field in sorted(
            pair.old.get("properties", {}).keys()
            - pair.new.get("properties", {}).keys()
        )
    )


def operation_removed(baseline: dict, spec: dict) -> list[Change]:
    old, new = _operations(baseline), _operations(spec)
    return [
        Change(
            "operation-removed",
            pointer(*old[key][1]),
            f"{key[0]} {key[1]}",
            f"Operation `{key[0]} {key[1]}` was removed.",
            f"restore {key[0]} {key[1]}, or publish the removal as a new API version.",
        )
        for key in sorted(old.keys() - new.keys())
    ]


def _parameters(doc: dict, op: dict, path_item: dict, path: Path) -> dict:
    """`(location, name)` to the parameter, with the path-level parameters first."""
    found = {}
    for source, source_path in (
        (path_item.get("parameters", []), (*path[:2], "parameters")),
        (op.get("parameters", []), (*path, "parameters")),
    ):
        for index, parameter in enumerate(source):
            node, _ = resolve_ref(doc, parameter, (*source_path, str(index)))
            if "in" in node and "name" in node:
                found[(node["in"], node["name"])] = node
    return found


def parameter_removed(baseline: dict, spec: dict) -> list[Change]:
    changes = []
    for b_op, s_op, path in _shared_operations(baseline, spec):
        old = _parameters(baseline, b_op, baseline["paths"][path[1]], path)
        new = _parameters(spec, s_op, spec["paths"][path[1]], path)
        for where, name in sorted(old.keys() - new.keys()):
            changes.append(
                Change(
                    "parameter-removed",
                    pointer(*path),
                    name,
                    f"Parameter `{name}` ({where}) was removed.",
                    f"restore {name}, or publish the removal as a new API version.",
                )
            )
    return changes


def status_code_removed(baseline: dict, spec: dict) -> list[Change]:
    return [
        Change(
            "status-code-removed",
            pointer(*path, "responses"),
            status,
            f"Status code `{status}` was removed.",
            f"restore the {status} response, or publish the removal as a new API version.",
        )
        for b_op, s_op, path in _shared_operations(baseline, spec)
        for status in sorted(
            b_op.get("responses", {}).keys() - s_op.get("responses", {}).keys()
        )
    ]


def _enum_key(value: Any) -> tuple:
    """A key that tells `true` from `1` and `null` from `"null"`."""
    if value is None:
        return ("null",)
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, (int, float)):
        return ("number", value)
    return (type(value).__name__, _render(value))


def _removed_enum_values(pair: SchemaPair) -> list:
    kept = {_enum_key(value) for value in pair.new.get("enum", [])}
    return [v for v in pair.old.get("enum", []) if _enum_key(v) not in kept]


def response_enum_value_removed(baseline: dict, spec: dict) -> list[Change]:
    return _unique(
        Change(
            "response-enum-value-removed",
            pair.old_location,
            _render(value),
            f"Enum value `{_render(value)}` of `{pair.name}` was removed from a response.",
            f"restore {_render(value)}, or publish the removal as a new API version.",
        )
        for pair in _schema_pairs(baseline, spec, RESPONSE)
        if pair.name
        for value in _removed_enum_values(pair)
    )


def type_changed(baseline: dict, spec: dict) -> list[Change]:
    return _unique(
        Change(
            "type-changed",
            pair.location,
            pair.name,
            f"Type of `{pair.name}` changed from `{_render(pair.old['type'])}` to `{_render(pair.new.get('type'))}`.",
            f"restore the previous type of {pair.name}.",
        )
        for pair in _both_roles(baseline, spec)
        if pair.name and "type" in pair.old and pair.old["type"] != pair.new.get("type")
    )


def maximum_lowered(baseline: dict, spec: dict) -> list[Change]:
    return _unique(
        Change(
            "maximum-lowered",
            pair.location,
            pair.name,
            f"Maximum of `{pair.name}` was lowered from {pair.old['maximum']} to {pair.new['maximum']}.",
            f"restore the previous maximum of {pair.name}.",
        )
        for pair in _schema_pairs(baseline, spec, REQUEST)
        if pair.name
        and "maximum" in pair.old
        and "maximum" in pair.new
        and pair.new["maximum"] < pair.old["maximum"]
    )


def minimum_raised(baseline: dict, spec: dict) -> list[Change]:
    return _unique(
        Change(
            "minimum-raised",
            pair.location,
            pair.name,
            f"Minimum of `{pair.name}` was raised from {pair.old['minimum']} to {pair.new['minimum']}.",
            f"restore the previous minimum of {pair.name}.",
        )
        for pair in _schema_pairs(baseline, spec, REQUEST)
        if pair.name
        and "minimum" in pair.old
        and "minimum" in pair.new
        and pair.new["minimum"] > pair.old["minimum"]
    )


def _field_sets(pair: SchemaPair) -> tuple[set, set, set, set]:
    return (
        set(pair.old.get("properties", {})),
        set(pair.new.get("properties", {})),
        set(pair.old.get("required", [])),
        set(pair.new.get("required", [])),
    )


def optional_field_made_required(baseline: dict, spec: dict) -> list[Change]:
    changes = []
    for pair in _schema_pairs(baseline, spec, REQUEST):
        old_fields, new_fields, old_required, new_required = _field_sets(pair)
        for field in sorted((old_fields & new_fields & new_required) - old_required):
            changes.append(
                Change(
                    "optional-field-made-required",
                    pair.location,
                    field,
                    f"Optional field `{field}` became required.",
                    f"remove {field} from the required list.",
                )
            )
    return _unique(iter(changes))


def required_field_added(baseline: dict, spec: dict) -> list[Change]:
    changes = []
    for pair in _schema_pairs(baseline, spec, REQUEST):
        old_fields, new_fields, _, new_required = _field_sets(pair)
        for field in sorted((new_fields - old_fields) & new_required):
            changes.append(
                Change(
                    "required-field-added",
                    pair.location,
                    field,
                    f"Required request field `{field}` was added.",
                    f"remove {field} from the required list.",
                )
            )
    return _unique(iter(changes))


def optional_field_added(baseline: dict, spec: dict) -> list[Change]:
    changes = []
    for pair in _both_roles(baseline, spec):
        old_fields, new_fields, _, new_required = _field_sets(pair)
        for field in sorted((new_fields - old_fields) - new_required):
            changes.append(
                Change(
                    ADDITIVE_CLASS,
                    pair.location,
                    field,
                    f"Optional field `{field}` was added.",
                    "",
                )
            )
    return _unique(iter(changes))


CheckFn = Callable[[dict, dict], list[Change]]

BREAKING_CLASSES: dict[str, CheckFn] = {
    "field-removed": field_removed,
    "operation-removed": operation_removed,
    "parameter-removed": parameter_removed,
    "status-code-removed": status_code_removed,
    "response-enum-value-removed": response_enum_value_removed,
    "type-changed": type_changed,
    "maximum-lowered": maximum_lowered,
    "minimum-raised": minimum_raised,
    "optional-field-made-required": optional_field_made_required,
    "required-field-added": required_field_added,
}


def evaluate(
    baseline: dict, spec: dict, classes: dict[str, CheckFn] | None = None
) -> dict[str, list[Change]]:
    """Each breaking class and the changes it found. Every class is present."""
    classes = BREAKING_CLASSES if classes is None else classes
    return {klass: check(baseline, spec) for klass, check in classes.items()}


def report(
    baseline: dict,
    spec: dict,
    classes: dict[str, CheckFn] | None = None,
    additive: CheckFn = optional_field_added,
) -> Report:
    found = evaluate(baseline, spec, classes)
    return Report(
        [change for changes in found.values() for change in changes],
        additive(baseline, spec),
    )


# The consumer diff: the pinned spec against the latest spec, kept to the
# removals that the client uses. A call is `{"operation": "GET /orders/{id}",
# "parameters": ["id", "expand"]}`.

CONSUMER_CLASSES: dict[str, CheckFn] = {
    "operation-removed": operation_removed,
    "parameter-removed": parameter_removed,
}
CONSUMER_HINTS = {
    "operation-removed": "stop calling {name}, or ask the provider to restore it.",
    "parameter-removed": "stop sending {name}, or ask the provider to restore it.",
}

Calls = list[dict[str, Any]]
UsedFn = Callable[[Change, "Calls | None"], bool]


def uses(change: Change, calls: Calls | None) -> bool:
    """Whether the client uses what the change removes. With no call list, the
    client counts as using every operation and parameter."""
    if calls is None:
        return True
    for call in calls:
        method, url = call["operation"].split(" ", 1)
        if change.location == pointer("paths", url, method.lower()) and (
            change.klass == "operation-removed" or change.name in call["parameters"]
        ):
            return True
    return False


def consumer_report(
    pinned: dict, latest: dict, calls: Calls | None, used: UsedFn = uses
) -> Report:
    changes = [
        change._replace(hint=CONSUMER_HINTS[klass].format(name=change.name))
        for klass, check in CONSUMER_CLASSES.items()
        for change in check(pinned, latest)
        if used(change, calls)
    ]
    return Report(changes, [])
