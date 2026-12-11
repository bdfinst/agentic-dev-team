"""A reference evaluator for the checks in `references/rest/provider-tests.md`.

It reads a JSON OpenAPI document, builds one request for each example of each
operation, sends each one through a `send` function, and judges the answer. The
tests use it two ways: to show that each check fails its seeded-bad provider, and
as the oracle that the real conformance tool must agree with.

The requests come from the examples in the spec and from nothing else, so there is
no seed: one spec gives one set of requests. A `CheckSpec` holds the rule that
judges one answer (`problems`), so a test can replace it and see a test fail. The
`cases_of` argument of `run` does the same for the requests.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from contract_testing_lint_evaluator import (
    _exception_reason,
    _operations,
    _resolve,
    pointer,
)
from contract_testing_openapi_text import path_segment, query_string

BODY_MISMATCH = "response-body-mismatch"
STATUS_UNDOCUMENTED = "status-code-undocumented"
ERROR_BODY_SHAPE = "error-body-wrong-shape"
EXTRA_FIELD_REJECTED = "extra-field-request-rejected"

JSON = "application/json"
EXAMPLE = "example"
EXTRA_FIELD = "extra-field"
EXTRA_FIELD_EXEMPT = "extra-field-exempt"
NO_EXTRA_FIELD_EXAMPLE = "no request example holds an extra field"
EXCEPTION_RECORDED = "the request schema records the reject-unknown-fields exception"

CONFORMANCE_COMMAND = (
    "schemathesis run <spec> --url <base-url> --phases examples --checks all "
    "--generation-database none"
)


class Request(NamedTuple):
    method: str
    path: str
    headers: tuple[tuple[str, str], ...]
    body: str | None


class Case(NamedTuple):
    """One request from the examples, the operation it calls, and its kind: a plain
    `example`, an `extra-field` example, or an extra-field example whose request
    schema records the reject-unknown-fields exception."""

    request: Request
    operation: str
    path: tuple[str, ...]
    kind: str
    extra_fields: tuple[str, ...]


class Exchange(NamedTuple):
    """One answer, with the response that the spec documents for its status."""

    case: Case
    status: int
    body: str
    doc: dict
    operation: dict
    key: str | None
    response: dict | None


class CheckSpec(NamedTuple):
    name: str
    requirement: str
    hint: str
    problems: Callable[[Exchange], list[str]]
    where: Callable[[Exchange], tuple[str, ...]]


class Finding(NamedTuple):
    check: str
    location: str
    case: Case
    status: int
    problems: tuple[str, ...]
    hint: str

    def render(self) -> str:
        request = self.case.request
        shown = f"`{request.method} {request.path}`"
        if request.body is not None:
            shown += f" with body `{request.body}`"
        return (
            f"{self.check} {self.location} Request {shown} "
            f"returned status `{self.status}`. {' '.join(self.problems)} "
            f"Fix: {self.hint}"
        )


class ConformanceRun(NamedTuple):
    operations: int
    requests: int
    findings: list[Finding]
    extra_field_replay: str | None

    @property
    def passes(self) -> bool:
        return not self.findings and self.operations > 0

    def lines(self) -> list[str]:
        lines = [finding.render() for finding in self.findings]
        lines += [f"operations: {self.operations}", f"requests: {self.requests}"]
        if self.extra_field_replay is not None:
            lines.append(
                f"extra-field replay: not applicable ({self.extra_field_replay})"
            )
        return lines


# --- reading the spec ------------------------------------------------------


def _node(doc: dict, node: Any) -> Any:
    return _resolve(doc, node, ())[0]


def _example_values(doc: dict, holder: dict) -> list[Any]:
    values = [holder["example"]] if "example" in holder else []
    for example in holder.get("examples", {}).values():
        example = _node(doc, example)
        if "value" in example:
            values.append(example["value"])
    return values


def _fallback(doc: dict, schema: dict) -> Any:
    """A value that follows `schema`, for an input that has no example."""
    schema = _node(doc, schema)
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
    properties = schema.get("properties", {})
    return {
        name: _fallback(doc, properties.get(name, {}))
        for name in schema.get("required", [])
    }


def _json_media(doc: dict, holder: Any) -> dict | None:
    return _node(doc, holder).get("content", {}).get(JSON)


def _body_schema(doc: dict, holder: Any) -> dict | None:
    media = _json_media(doc, holder)
    return _node(doc, media["schema"]) if media and "schema" in media else None


def _documented_response(
    operation: dict, doc: dict, status: int
) -> tuple[str, dict] | None:
    """The key and the response that document `status`: its code, then its range,
    then `default`."""
    responses = {str(key).upper(): key for key in operation.get("responses", {})}
    for name in (str(status), f"{status // 100}XX", "DEFAULT"):
        if name in responses:
            key = responses[name]
            return str(key), _node(doc, operation["responses"][key])
    return None


# --- the requests ----------------------------------------------------------


def _request_values(doc: dict, operation: dict) -> tuple[list[dict], list[Any]]:
    """The path and query parameters that the request carries, each with its values,
    and the values of the request body."""
    parameters = []
    for parameter in operation.get("parameters", []):
        parameter = _node(doc, parameter)
        if parameter.get("in") == "path" or (
            parameter.get("in") == "query" and parameter.get("required")
        ):
            values = _example_values(doc, parameter) or [
                _fallback(doc, parameter.get("schema", {}))
            ]
            parameters.append({"parameter": parameter, "values": values})
    bodies = []
    media = _json_media(doc, operation.get("requestBody", {}))
    if media is not None:
        bodies = _example_values(doc, media)
        if not bodies and "schema" in media:
            bodies = [_fallback(doc, media["schema"])]
    return parameters, bodies


def _kind_of(doc: dict, operation: dict, body: Any) -> tuple[str, tuple[str, ...]]:
    schema = _body_schema(doc, operation.get("requestBody", {}))
    if schema is None or not isinstance(body, dict):
        return EXAMPLE, ()
    extra = tuple(name for name in body if name not in schema.get("properties", {}))
    if not extra:
        return EXAMPLE, ()
    exempt = _exception_reason(schema) is not None
    return (EXTRA_FIELD_EXEMPT if exempt else EXTRA_FIELD), extra


def cases(doc: dict) -> Iterator[Case]:
    """One request for each example of each operation. The k-th request takes the
    k-th example of each input, and starts again at the first when an input has
    fewer."""
    for op_path, operation in _operations(doc):
        _, url, method = op_path
        parameters, bodies = _request_values(doc, operation)
        count = max([1, len(bodies), *(len(p["values"]) for p in parameters)])
        for index in range(count):
            path, query = url, {}
            for entry in parameters:
                parameter = entry["parameter"]
                value = entry["values"][index % len(entry["values"])]
                if parameter["in"] == "path":
                    path = path.replace(
                        "{" + parameter["name"] + "}", path_segment(value)
                    )
                else:
                    query[parameter["name"]] = value
            if query:
                path += "?" + query_string(query)
            body = bodies[index % len(bodies)] if bodies else None
            headers = (("Accept", JSON),)
            raw = None
            if body is not None:
                headers += (("Content-Type", JSON),)
                raw = json.dumps(body)
            kind, extra = _kind_of(doc, operation, body)
            yield Case(
                Request(method.upper(), path, headers, raw),
                f"{method.upper()} {url}",
                op_path,
                kind,
                extra,
            )


# --- the schema of a response ----------------------------------------------


def _is_type(value: Any, kind: str) -> bool:
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    expected = {
        "string": str,
        "boolean": bool,
        "object": dict,
        "array": list,
    }.get(kind)
    return expected is None or isinstance(value, expected)


def _type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    return {
        str: "a string",
        int: "an integer",
        float: "a number",
        dict: "an object",
        list: "an array",
    }.get(type(value), "of another type")


def schema_problems(doc: dict, schema: dict, value: Any, label: str = "") -> list[str]:
    """Each way that `value` breaks `schema`, as one sentence each. `label` is the
    path of `value` in the body, such as `owner.name` or `tags[1]`; it is empty for
    the body. It reads `type`, `nullable`, `enum`, `properties`, `required`,
    `additionalProperties: false`, and `items`."""
    schema = _node(doc, schema)
    name = f"field `{label}`" if label else "body"
    if value is None:
        if schema.get("nullable"):
            return []
        return [f"The {name} is null, and the schema does not allow null."]
    kind = schema.get("type") or ("object" if "properties" in schema else None)
    if kind and not _is_type(value, kind):
        article = "an" if kind[0] in "aeiou" else "a"
        return [
            (
                f"The {name} is {_type_name(value)}, "
                f"and the schema asks for {article} {kind}."
            )
        ]
    if "enum" in schema and value not in schema["enum"]:
        return [f"The {name} holds `{value}`, which the schema does not list."]
    problems: list[str] = []
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        dotted = f"{label}." if label else ""
        for field in schema.get("required", []):
            if field not in value:
                problems.append(
                    f"The {name} is missing the required field `{dotted}{field}`."
                )
        for field, item in value.items():
            if field in properties:
                problems += schema_problems(
                    doc, properties[field], item, f"{dotted}{field}"
                )
            elif schema.get("additionalProperties") is False:
                problems.append(
                    f"The {name} has an undocumented field `{dotted}{field}`."
                )
    elif isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            problems += schema_problems(doc, schema["items"], item, f"{label}[{index}]")
    return problems


def _response_problems(exchange: Exchange) -> list[str]:
    if exchange.response is None:
        return []
    schema = _body_schema(exchange.doc, exchange.response)
    if schema is None:
        return []
    try:
        value = json.loads(exchange.body)
    except ValueError:
        return ["The body is not JSON."]
    return schema_problems(exchange.doc, schema, value)


def _is_success(exchange: Exchange) -> bool:
    return 200 <= exchange.status < 300


def _body_mismatch(exchange: Exchange) -> list[str]:
    return _response_problems(exchange) if _is_success(exchange) else []


def _error_body_shape(exchange: Exchange) -> list[str]:
    return [] if _is_success(exchange) else _response_problems(exchange)


def _status_undocumented(exchange: Exchange) -> list[str]:
    if exchange.response is not None:
        return []
    documented = ", ".join(
        f"`{key}`" for key in exchange.operation.get("responses", {})
    )
    return [f"The operation documents {documented or 'no response'}."]


def _extra_field_rejected(exchange: Exchange) -> list[str]:
    if exchange.case.kind != EXTRA_FIELD or not 400 <= exchange.status < 500:
        return []
    fields = ", ".join(f"`{name}`" for name in exchange.case.extra_fields)
    noun = "field" if len(exchange.case.extra_fields) == 1 else "fields"
    return [
        (
            f"The request holds the extra {noun} {fields}, "
            "which the request schema does not name."
        )
    ]


def _response_location(exchange: Exchange) -> tuple[str, ...]:
    return (*exchange.case.path, "responses", exchange.key or "")


def _responses_location(exchange: Exchange) -> tuple[str, ...]:
    return (*exchange.case.path, "responses")


def _request_location(exchange: Exchange) -> tuple[str, ...]:
    return (*exchange.case.path, "requestBody")


CHECKS: dict[str, CheckSpec] = {
    spec.name: spec
    for spec in (
        CheckSpec(
            BODY_MISMATCH,
            "P-1",
            "make the response body match the schema of this response in the spec.",
            _body_mismatch,
            _response_location,
        ),
        CheckSpec(
            STATUS_UNDOCUMENTED,
            "P-1",
            "return a status that the operation documents, or document this status in the spec.",
            _status_undocumented,
            _responses_location,
        ),
        CheckSpec(
            ERROR_BODY_SHAPE,
            "P-3",
            "make the error body match the schema of this response in the spec.",
            _error_body_shape,
            _response_location,
        ),
        CheckSpec(
            EXTRA_FIELD_REJECTED,
            "P-6",
            "accept the request and ignore the field that the request schema does not name.",
            _extra_field_rejected,
            _request_location,
        ),
    )
}


def _extra_field_replay(sent: list[Case]) -> str | None:
    """Why the run replayed no extra-field example, or `None` when it replayed one."""
    kinds = {case.kind for case in sent}
    if EXTRA_FIELD in kinds:
        return None
    return EXCEPTION_RECORDED if EXTRA_FIELD_EXEMPT in kinds else NO_EXTRA_FIELD_EXAMPLE


def run(
    doc: dict,
    send: Callable[[Request], Any],
    checks: dict[str, CheckSpec] | None = None,
    cases_of: Callable[[dict], Iterator[Case]] | None = None,
) -> ConformanceRun:
    """Send the request of each example and judge each answer. `send` returns an
    object with the `status` and the `body` text of the answer."""
    checks = CHECKS if checks is None else checks
    cases_of = cases if cases_of is None else cases_of
    sent: list[Case] = []
    findings = []
    for case in cases_of(doc):
        reply = send(case.request)
        sent.append(case)
        operation = _node(doc, doc["paths"][case.path[1]][case.path[2]])
        documented = _documented_response(operation, doc, reply.status)
        exchange = Exchange(
            case,
            reply.status,
            reply.body,
            doc,
            operation,
            documented[0] if documented else None,
            documented[1] if documented else None,
        )
        for check in checks.values():
            problems = check.problems(exchange)
            if problems:
                findings.append(
                    Finding(
                        check.name,
                        pointer(*check.where(exchange)),
                        case,
                        reply.status,
                        tuple(problems),
                        check.hint,
                    )
                )
    return ConformanceRun(
        len({case.operation for case in sent}),
        len(sent),
        findings,
        _extra_field_replay(sent),
    )
