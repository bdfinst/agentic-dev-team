"""What the reference evaluators share when they read a JSON OpenAPI document.

The `Request` that the evaluators build and send, the examples and fallback
values of an input, the JSON media and schema of a body holder, and the kind of a
request body. The conformance, fuzz, and consumer evaluators all read the spec
through these helpers, so each one reads one set of examples.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from contract_testing_lint_evaluator import exception_reason, resolve_ref

JSON = "application/json"

EXAMPLE = "example"
EXTRA_FIELD = "extra-field"
EXTRA_FIELD_EXEMPT = "extra-field-exempt"


class Request(NamedTuple):
    method: str
    path: str
    headers: tuple[tuple[str, str], ...]
    body: str | None


def node(doc: dict, value: Any) -> Any:
    """`value` with a local `$ref` followed to its target."""
    return resolve_ref(doc, value, ())[0]


def properties(doc: dict, schema: dict) -> dict[str, dict]:
    """The properties of `schema`, each with its `$ref` followed."""
    return {
        name: node(doc, prop) for name, prop in schema.get("properties", {}).items()
    }


def example_values(doc: dict, holder: dict) -> list[Any]:
    values = [holder["example"]] if "example" in holder else []
    for example in holder.get("examples", {}).values():
        example = node(doc, example)
        if "value" in example:
            values.append(example["value"])
    return values


def fallback(doc: dict, schema: dict) -> Any:
    """A value that follows `schema`, for an input that has no example."""
    schema = node(doc, schema)
    if "example" in schema:
        return schema["example"]
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    if kind == "string":
        return "a" * max(schema.get("minLength", 1), 1)
    if kind == "boolean":
        return True
    if kind == "array":
        return []
    schema_properties = schema.get("properties", {})
    return {
        name: fallback(doc, schema_properties.get(name, {}))
        for name in schema.get("required", [])
    }


def json_media(doc: dict, holder: Any) -> dict | None:
    return node(doc, holder).get("content", {}).get(JSON)


def body_schema(doc: dict, holder: Any) -> dict | None:
    media = json_media(doc, holder)
    return node(doc, media["schema"]) if media and "schema" in media else None


def _parameter_values(doc: dict, operation: dict) -> list[dict]:
    """The path and required query parameters of `operation`, each with its
    example values, or one fallback value when it has none."""
    entries = []
    for parameter in operation.get("parameters", []):
        parameter = node(doc, parameter)
        if parameter.get("in") == "path" or (
            parameter.get("in") == "query" and parameter.get("required")
        ):
            values = example_values(doc, parameter) or [
                fallback(doc, parameter.get("schema", {}))
            ]
            entries.append({"parameter": parameter, "values": values})
    return entries


def _body_values(doc: dict, operation: dict) -> list[Any]:
    """The example values of the request body, or one fallback value."""
    media = json_media(doc, operation.get("requestBody", {}))
    if media is None:
        return []
    bodies = example_values(doc, media)
    if not bodies and "schema" in media:
        bodies = [fallback(doc, media["schema"])]
    return bodies


def request_values(doc: dict, operation: dict) -> tuple[list[dict], list[Any]]:
    """The path and query parameters that the request carries, each with its values,
    and the values of the request body."""
    return _parameter_values(doc, operation), _body_values(doc, operation)


def kind_of(doc: dict, operation: dict, body: Any) -> tuple[str, tuple[str, ...]]:
    """The kind of a request body: a plain `example`, an `extra-field` example, or
    an extra-field example whose request schema records the reject-unknown-fields
    exception. The extra fields come with it."""
    schema = body_schema(doc, operation.get("requestBody", {}))
    if schema is None or not isinstance(body, dict):
        return EXAMPLE, ()
    extra = tuple(name for name in body if name not in schema.get("properties", {}))
    if not extra:
        return EXAMPLE, ()
    exempt = exception_reason(schema) is not None
    return (EXTRA_FIELD_EXEMPT if exempt else EXTRA_FIELD), extra
