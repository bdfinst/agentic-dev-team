"""A reference evaluator for the REST lint rules in `references/rest/lint-rules.md`.

It applies each documented rule to a JSON OpenAPI document with the stdlib
alone. The tests use it two ways: to show that each rule passes a compliant spec
and fails its seeded-bad spec, and as the oracle that the shipped ruleset must
agree with when the real linter runs.

A rule reads the spec after it follows each local `$ref`, and it reports a
finding at the place where the spec defines the schema.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple
from urllib.parse import unquote

HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
ERROR_STATUS = re.compile(r"^(4[0-9]{2}|4XX|default)$")
EXCEPTION_KEY = "x-contract-testing-reject-unknown-fields"
#: What JavaScript `String.prototype.trim` removes. Python `str.strip()` differs:
#: it removes `\x1c` to `\x1f` and `\x85`, and it keeps the byte order mark.
JS_WHITE_SPACE = (
    "\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
HONORED_EXCEPTION_RULE = "reject-unknown-fields-exception-honored"


class Finding(NamedTuple):
    rule: str
    location: str
    problem: str
    hint: str

    def render(self) -> str:
        return f"{self.rule} {self.location} {self.problem} Fix: {self.hint}"


class HonoredException(NamedTuple):
    """A recorded reject-unknown-fields exception that the lint honored.

    `schema` is `schema_name(location)`. The linter reports only the location
    and the reason, so a report derives the name from the location."""

    schema: str
    location: str
    reason: str

    @property
    def message(self) -> str:
        return f"Exception honored. Reason: {self.reason}"


COMPONENT_SCHEMAS = "#/components/schemas/"


def schema_name(location: str) -> str:
    """The component name for a named component schema; else the location."""
    name = location.removeprefix(COMPONENT_SCHEMAS)
    if location.startswith(COMPONENT_SCHEMAS) and "/" not in name:
        return name.replace("~1", "/").replace("~0", "~")
    return location


def pointer(*segments: str) -> str:
    """A JSON pointer, with `~` and `/` inside a segment escaped."""
    return "#" + "".join(
        "/" + seg.replace("~", "~0").replace("/", "~1") for seg in segments
    )


def resolve_ref(
    doc: dict, node: Any, path: tuple[str, ...]
) -> tuple[Any, tuple[str, ...]]:
    """Follow local `$ref` links; return the target node and its path. A `$ref`
    that does not start with `#/` points outside the file: the node stays as it is."""
    seen = set()
    while isinstance(node, dict) and "$ref" in node:
        ref = node["$ref"]
        if ref in seen or not isinstance(ref, str) or not ref.startswith("#/"):
            break
        seen.add(ref)
        path = tuple(
            seg.replace("~1", "/").replace("~0", "~")
            for seg in unquote(ref[2:]).split("/")
        )
        node = doc
        for seg in path:
            node = node[seg]
    return node, path


def _descendants(
    doc: dict, node: Any, path: tuple[str, ...], seen: set[tuple[str, ...]]
) -> Iterator[tuple[dict, tuple[str, ...]]]:
    """Every dict at or below `node`, once each, following `$ref` links."""
    node, path = resolve_ref(doc, node, path)
    if path in seen or not isinstance(node, (dict, list)):
        return
    seen.add(path)
    if isinstance(node, dict):
        yield node, path
        children = node.items()
    else:
        children = ((str(i), child) for i, child in enumerate(node))
    for key, child in children:
        yield from _descendants(doc, child, (*path, key), seen)


def iter_operations(doc: dict) -> Iterator[tuple[tuple[str, ...], dict]]:
    for url, item in doc.get("paths", {}).items():
        for method in HTTP_METHODS:
            if method in item:
                yield ("paths", url, method), item[method]


def _media_types(
    doc: dict, holder: Any, path: tuple[str, ...]
) -> Iterator[tuple[dict, tuple[str, ...]]]:
    holder, path = resolve_ref(doc, holder, path)
    for name, media in holder.get("content", {}).items():
        yield media, (*path, "content", name)


def _response_media(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    for op_path, op in iter_operations(doc):
        for status, response in op.get("responses", {}).items():
            yield from _media_types(doc, response, (*op_path, "responses", status))


def _request_media(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    for op_path, op in iter_operations(doc):
        if "requestBody" in op:
            yield from _media_types(doc, op["requestBody"], (*op_path, "requestBody"))


def _object_schemas(
    doc: dict, roots: Iterator[tuple[Any, tuple[str, ...]]]
) -> Iterator[tuple[dict, tuple[str, ...]]]:
    seen: set[tuple[str, ...]] = set()
    for root, path in roots:
        for node, node_path in _descendants(doc, root, path, seen):
            if node.get("type") == "object":
                yield node, node_path


def _body_schema_roots(doc: dict, media) -> Iterator[tuple[Any, tuple[str, ...]]]:
    for item, path in media:
        if "schema" in item:
            yield item["schema"], (*path, "schema")


def _response_object_schemas(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    roots = _body_schema_roots(doc, _response_media(doc))
    return _object_schemas(doc, roots)


def _request_object_schemas(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    roots = _body_schema_roots(doc, _request_media(doc))
    return _object_schemas(doc, roots)


def _all_schema_roots(doc: dict) -> Iterator[tuple[Any, tuple[str, ...]]]:
    yield from _body_schema_roots(doc, _request_media(doc))
    yield from _body_schema_roots(doc, _response_media(doc))
    for name, schema in doc.get("components", {}).get("schemas", {}).items():
        yield schema, ("components", "schemas", name)


def _schemas_with_properties(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    for node, path in _object_schemas(doc, _all_schema_roots(doc)):
        if isinstance(node.get("properties"), dict):
            yield node, path


def response_schemas_closed(doc: dict) -> list[Finding]:
    return [
        Finding(
            "response-schemas-closed",
            pointer(*path),
            "Response object schema is open.",
            "set additionalProperties: false on this schema.",
        )
        for node, path in _response_object_schemas(doc)
        if node.get("additionalProperties") is not False
    ]


def _closed_request_schemas(doc: dict) -> Iterator[tuple[dict, tuple[str, ...]]]:
    for node, path in _request_object_schemas(doc):
        if node.get("additionalProperties") is False:
            yield node, path


def exception_reason(schema: dict) -> str | None:
    """The reason of the recorded exception, or `None` when it has no usable one."""
    exception = schema.get(EXCEPTION_KEY)
    reason = exception.get("reason") if isinstance(exception, dict) else None
    trimmed = reason.strip(JS_WHITE_SPACE) if isinstance(reason, str) else ""
    return trimmed or None


def request_schemas_stay_open(doc: dict) -> list[Finding]:
    findings = []
    for node, path in _closed_request_schemas(doc):
        if exception_reason(node) is not None:
            continue
        if EXCEPTION_KEY in node:
            problem = "Reject-unknown-fields exception has no reason."
            hint = f"add a non-empty reason string to {EXCEPTION_KEY}."
        else:
            problem = "Request object schema rejects unknown fields."
            hint = "remove additionalProperties: false from this schema."
        findings.append(
            Finding("request-schemas-stay-open", pointer(*path), problem, hint)
        )
    return findings


def honored_exceptions(doc: dict) -> list[HonoredException]:
    """Each exception that lets a closed request schema pass, for the report."""
    return sorted(
        HonoredException(schema_name(pointer(*path)), pointer(*path), reason)
        for node, path in _closed_request_schemas(doc)
        if (reason := exception_reason(node)) is not None
    )


def required_fields_listed(doc: dict) -> list[Finding]:
    return [
        Finding(
            "required-fields-listed",
            pointer(*path),
            "Object schema lists no required fields.",
            "add a required list that names each field that is always present.",
        )
        for node, path in _schemas_with_properties(doc)
        if "required" not in node
    ]


def optional_fields_state_nullable(doc: dict) -> list[Finding]:
    findings = []
    for node, path in _schemas_with_properties(doc):
        if not isinstance(node.get("required"), list):
            continue
        for name, field in node["properties"].items():
            field, _ = resolve_ref(doc, field, (*path, "properties", name))
            if name not in node["required"] and not isinstance(
                field.get("nullable"), bool
            ):
                findings.append(
                    Finding(
                        "optional-fields-state-nullable",
                        pointer(*path, "properties", name),
                        f"Optional field {name} does not state nullability.",
                        f"add nullable: true or nullable: false to {name}.",
                    )
                )
    return findings


def operations_list_error_responses(doc: dict) -> list[Finding]:
    return [
        Finding(
            "operations-list-error-responses",
            pointer(*op_path, "responses"),
            "Operation lists no 4xx response and no default response.",
            "add a 4xx or default response with a body schema.",
        )
        for op_path, op in iter_operations(doc)
        if "responses" in op
        and not any(ERROR_STATUS.match(status) for status in op["responses"])
    ]


def operation_bodies_have_examples(doc: dict) -> list[Finding]:
    media = [*_request_media(doc), *_response_media(doc)]
    findings = (
        Finding(
            "operation-bodies-have-examples",
            pointer(*path),
            "Body has no example.",
            "add an examples entry with a value to this media type.",
        )
        for item, path in media
        if "example" not in item and "examples" not in item
    )
    return list(dict.fromkeys(findings))


RULES: dict[str, Callable[[dict], list[Finding]]] = {
    "response-schemas-closed": response_schemas_closed,
    "required-fields-listed": required_fields_listed,
    "optional-fields-state-nullable": optional_fields_state_nullable,
    "operations-list-error-responses": operations_list_error_responses,
    "operation-bodies-have-examples": operation_bodies_have_examples,
    "request-schemas-stay-open": request_schemas_stay_open,
}


def evaluate(
    doc: dict, rules: dict[str, Callable[[dict], list[Finding]]] = RULES
) -> dict[str, list[Finding]]:
    """The findings of every rule, keyed by rule name. Every rule is evaluated."""
    return {name: sorted(rule(doc)) for name, rule in rules.items()}
