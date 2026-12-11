"""A reference evaluator for the checks in `references/rest/consumer-tests.md`.

It reads a JSON OpenAPI document and drives a client through two phases. The
request phase calls the client once for each example of each operation, records
the requests that it sends, and validates each one against the spec. The
tolerance phase builds the five response variants from the response examples of
the spec, serves each one to the client, and fails when the client rejects it.

The examples come from the spec and from nothing else, and are read through the
same helpers as the conformance evaluator, so a provider test and a consumer test
read one set of examples. The client-specific part is a `suite`: the `CALLS` that
send each operation, and `check_reads_interface`, which asserts what the client
reads. The three arguments `calls_of`, `served_of`, and `request_breaks` of `run`
let a test replace the calls, the variants, and the request validation, and see
a test fail.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from contract_testing_conformance_evaluator import schema_problems
from contract_testing_conformance_stub import Response
from contract_testing_lint_evaluator import iter_operations, pointer
from contract_testing_openapi import (
    EXAMPLE,
    Request,
    body_schema,
    example_values,
    fallback,
    json_media,
    kind_of,
    properties,
    request_values,
)

REQUEST_BREAKS_SCHEMA = "request-breaks-schema"
REQUEST_OPERATION_UNDEFINED = "request-operation-undefined"

EXTRA_FIELD = "extra-field"
UNKNOWN_ENUM_VALUE = "unknown-enum-value"
OMITTED_OPTIONAL_FIELD = "omitted-optional-field"
NULL = "null"
DOCUMENTED_ERROR = "documented-error"
VARIANTS = (
    EXTRA_FIELD,
    UNKNOWN_ENUM_VALUE,
    OMITTED_OPTIONAL_FIELD,
    NULL,
    DOCUMENTED_ERROR,
)

# What the run adds to an example to build a variant that the spec does not list.
UNLISTED_FIELD = "unlistedField"
UNLISTED_ENUM_VALUE = "unlisted-value"

PASSED = "passed"
FAILED = "failed"
NOT_APPLICABLE = {
    EXTRA_FIELD: "no response example is an object",
    UNKNOWN_ENUM_VALUE: "no response example holds an enumerated field",
    OMITTED_OPTIONAL_FIELD: "no response example holds an optional field",
    NULL: "no response example holds a nullable field",
    DOCUMENTED_ERROR: "no operation documents an error response with an example",
}
NO_CALL_REACHES_OPERATION = "no call reaches the operation that holds the example"


def tolerance_check(variant: str) -> str:
    return f"client-rejects-{variant}"


class CheckSpec(NamedTuple):
    name: str
    requirement: str
    hint: str


CHECKS: dict[str, CheckSpec] = {
    spec.name: spec
    for spec in (
        CheckSpec(
            REQUEST_BREAKS_SCHEMA,
            "C-1",
            "send a request body that matches the request schema in the spec.",
        ),
        CheckSpec(
            REQUEST_OPERATION_UNDEFINED,
            "C-1",
            "call an operation that the spec defines, or add the operation to the spec.",
        ),
        CheckSpec(
            tolerance_check(EXTRA_FIELD),
            "C-3",
            "ignore a response field that the spec does not name.",
        ),
        CheckSpec(
            tolerance_check(UNKNOWN_ENUM_VALUE),
            "C-4",
            "accept an enumerated value that the spec does not list, and keep the required fields.",
        ),
        CheckSpec(
            tolerance_check(OMITTED_OPTIONAL_FIELD),
            "C-5",
            "treat an optional field that the response omits as absent.",
        ),
        CheckSpec(
            tolerance_check(NULL),
            "C-5",
            "accept a null in a field that the spec marks nullable.",
        ),
        CheckSpec(
            tolerance_check(DOCUMENTED_ERROR),
            "C-6",
            "handle each error response that the spec documents.",
        ),
    )
}


class Call(NamedTuple):
    """One call of the client, from the examples of one operation."""

    operation: str
    path: tuple[str, ...]
    params: dict[str, Any]
    body: Any


class Served(NamedTuple):
    """One response variant: the answer served to the client, and where in the
    spec the example under it sits."""

    variant: str
    operation: str
    path: tuple[str, ...]
    status: int
    body: Any
    location: tuple[str, ...]


class Finding(NamedTuple):
    check: str
    location: str
    subject: str
    problems: tuple[str, ...]
    hint: str
    variant: str | None

    def render(self) -> str:
        return (
            f"{self.check} {self.location} {self.subject} "
            f"{' '.join(self.problems)} Fix: {self.hint}"
        )


class ConsumerRun(NamedTuple):
    operations: int
    requests: int
    findings: list[Finding]
    variants: dict[str, str]

    @property
    def passes(self) -> bool:
        return not self.findings and self.operations > 0

    def lines(self) -> list[str]:
        lines = [finding.render() for finding in self.findings]
        lines += [f"operations: {self.operations}", f"requests: {self.requests}"]
        lines += [f"variant {name}: {result}" for name, result in self.variants.items()]
        return lines


# --- the calls: one for each example of each operation ----------------------


def calls(doc: dict) -> Iterator[Call]:
    """One call for each example of each operation. The k-th call takes the k-th
    example of each input, and starts again at the first when an input has fewer.
    A body example that holds a field the request schema does not name is for the
    provider's replay, and the client sends no such request. An operation with no
    other body example sends one call with a body that follows the schema."""
    for op_path, operation in iter_operations(doc):
        _, url, method = op_path
        parameters, bodies = request_values(doc, operation)
        sendable = [
            body for body in bodies if kind_of(doc, operation, body)[0] == EXAMPLE
        ]
        if bodies and not sendable:
            schema = body_schema(doc, operation.get("requestBody", {}))
            sendable = [fallback(doc, schema)]
        count = max([1, len(sendable), *(len(p["values"]) for p in parameters)])
        for index in range(count):
            body = sendable[index % len(sendable)] if sendable else None
            params = {
                entry["parameter"]["name"]: entry["values"][
                    index % len(entry["values"])
                ]
                for entry in parameters
            }
            yield Call(f"{method.upper()} {url}", op_path, params, body)


# --- the request phase -------------------------------------------------------


def _template_pattern(url: str) -> re.Pattern:
    escaped = re.escape(url)
    return re.compile(re.sub(r"\\\{[^}]+\\\}", "[^/]+", escaped))


def match_operation(doc: dict, request: Request) -> tuple[tuple[str, ...], dict] | None:
    """The operation of the spec that the request calls, by method and path."""
    path = request.path.split("?")[0]
    for op_path, operation in iter_operations(doc):
        _, url, method = op_path
        if method.upper() == request.method and _template_pattern(url).fullmatch(path):
            return op_path, operation
    return None


def request_breaks(
    doc: dict, request: Request
) -> list[tuple[str, tuple[str, ...], list[str]]]:
    """Each way that the request breaks the spec, as the check, the location of the
    rule in the spec, and one sentence for each problem. It judges the operation and
    the body, and no parameter."""
    matched = match_operation(doc, request)
    if matched is None:
        problem = f"The spec defines no operation `{request.method} {request.path}`."
        return [(REQUEST_OPERATION_UNDEFINED, ("paths",), [problem])]
    op_path, operation = matched
    holder = operation.get("requestBody", {})
    schema = body_schema(doc, holder)
    if schema is None:
        return []
    if request.body is None:
        problems = ["The request has no body, and the spec asks for one."]
    else:
        problems = schema_problems(doc, schema, json.loads(request.body))
    if not problems:
        return []
    return [(REQUEST_BREAKS_SCHEMA, (*op_path, "requestBody"), problems)]


def _error_example(doc: dict) -> Any:
    for op_path, operation in iter_operations(doc):
        for example in _response_examples(doc, operation, op_path):
            if not 200 <= example.status < 300:
                return example.body
    return {}


class Recorder:
    """A transport that records each request. It answers a request to a defined
    operation with the first success example of that operation, and any other
    request with the first error example of the spec, so the client reads an
    answer that the spec documents."""

    def __init__(self, doc: dict):
        self.doc = doc
        self.requests: list[Request] = []

    def __call__(self, request: Request) -> Response:
        self.requests.append(request)
        matched = match_operation(self.doc, request)
        if matched is not None:
            for example in _response_examples(self.doc, matched[1], matched[0]):
                if 200 <= example.status < 300:
                    return Response(example.status, json.dumps(example.body))
        return Response(404, json.dumps(_error_example(self.doc)))


def _request_subject(request: Request) -> str:
    shown = f"`{request.method} {request.path}`"
    if request.body is not None:
        shown += f" with body `{request.body}`"
    return f"Request {shown}."


# --- the tolerance phase -----------------------------------------------------


class Example(NamedTuple):
    status: int
    body: Any
    schema: dict | None
    location: tuple[str, ...]


def _response_examples(
    doc: dict, operation: dict, op_path: tuple[str, ...]
) -> Iterator[Example]:
    """The first JSON example of each response that the operation documents under a
    status code. A response under a range or `default` is not served."""
    for key, response in operation.get("responses", {}).items():
        if not str(key).isdigit():
            continue
        media = json_media(doc, response)
        values = example_values(doc, media) if media is not None else []
        if values:
            yield Example(
                int(key),
                values[0],
                body_schema(doc, response),
                (*op_path, "responses", str(key)),
            )


def _with_extra_field(doc: dict, schema: dict, body: dict) -> dict | None:
    return {**body, UNLISTED_FIELD: True}


def _with_unknown_enum_value(doc: dict, schema: dict, body: dict) -> dict | None:
    for name, prop in properties(doc, schema).items():
        if name in body and "enum" in prop:
            return {**body, name: UNLISTED_ENUM_VALUE}
    return None


def _without_optional_field(doc: dict, schema: dict, body: dict) -> dict | None:
    for name in properties(doc, schema):
        if name in body and name not in schema.get("required", []):
            return {key: value for key, value in body.items() if key != name}
    return None


def _with_null(doc: dict, schema: dict, body: dict) -> dict | None:
    for name, prop in properties(doc, schema).items():
        if name in body and prop.get("nullable"):
            return {**body, name: None}
    return None


BUILDERS: dict[str, Callable[[dict, dict, dict], dict | None]] = {
    EXTRA_FIELD: _with_extra_field,
    UNKNOWN_ENUM_VALUE: _with_unknown_enum_value,
    OMITTED_OPTIONAL_FIELD: _without_optional_field,
    NULL: _with_null,
}


def _example_variants(
    doc: dict, op_path: tuple[str, ...], label: str, example: Example
) -> Iterator[Served]:
    """The variants of one response example: an error example as it stands, and a
    success example once for each builder that has a field to change."""
    if not 200 <= example.status < 300:
        yield Served(
            DOCUMENTED_ERROR,
            label,
            op_path,
            example.status,
            example.body,
            example.location,
        )
    elif isinstance(example.body, dict) and example.schema is not None:
        for name, build in BUILDERS.items():
            body = build(doc, example.schema, example.body)
            if body is not None:
                yield Served(
                    name, label, op_path, example.status, body, example.location
                )


def variants(doc: dict) -> Iterator[Served]:
    """The variants to serve. A success example gives one variant for each builder
    that has a field to change, and an error example is served as it stands."""
    for op_path, operation in iter_operations(doc):
        label = f"{op_path[2].upper()} {op_path[1]}"
        for example in _response_examples(doc, operation, op_path):
            yield from _example_variants(doc, op_path, label, example)


def _served_subject(served: Served) -> str:
    return (
        f"Variant `{served.variant}` of `{served.operation}` served status "
        f"`{served.status}` with body `{json.dumps(served.body)}`."
    )


def _tolerance_problems(suite, client, call: Call, served: Served) -> list[str]:
    """Why the client does not tolerate the variant. Empty when it does."""
    try:
        result = suite.CALLS[call.operation](client, call)
    except Exception as error:  # noqa: BLE001 - whatever the client raises is the signal
        return [f"The client raised `{type(error).__name__}`: {error}."]
    try:
        suite.check_reads_interface(result, served.variant == DOCUMENTED_ERROR)
    except AssertionError as error:
        return [f"The client's result fails the interface check: {error}."]
    return []


# --- the run ---------------------------------------------------------------


def _request_findings(
    doc: dict, request: Request, request_breaks_of: Callable
) -> list[Finding]:
    return [
        Finding(
            check,
            pointer(*where),
            _request_subject(request),
            tuple(problems),
            CHECKS[check].hint,
            None,
        )
        for check, where, problems in request_breaks_of(doc, request)
    ]


def _request_phase(
    doc: dict,
    made: list[Call],
    make_client: Callable[[Callable], Any],
    suite,
    request_breaks_of: Callable,
) -> tuple[Recorder, list[Finding]]:
    """Call the client for each call, and validate each request that it sends."""
    findings: list[Finding] = []
    recorder = Recorder(doc)
    client = make_client(recorder)
    for call in made:
        before = len(recorder.requests)
        suite.CALLS[call.operation](client, call)
        for request in recorder.requests[before:]:
            findings += _request_findings(doc, request, request_breaks_of)
    return recorder, findings


def _tolerance_phase(
    doc: dict,
    made: list[Call],
    make_client: Callable[[Callable], Any],
    suite,
    served_of: Callable[[dict], Iterator[Served]],
) -> tuple[list[Finding], set[str], set[str]]:
    """Serve each variant to the client. Returns the findings, the variants that
    were served, and the variants that no call reaches."""
    first_call = {call.operation: call for call in reversed(made)}
    findings: list[Finding] = []
    served_variants: set[str] = set()
    unreached: set[str] = set()
    for served in served_of(doc):
        call = first_call.get(served.operation)
        if call is None:
            unreached.add(served.variant)
            continue
        served_variants.add(served.variant)
        answer = Response(served.status, json.dumps(served.body))
        problems = _tolerance_problems(
            suite, make_client(lambda _request, answer=answer: answer), call, served
        )
        if problems:
            check = tolerance_check(served.variant)
            findings.append(
                Finding(
                    check,
                    pointer(*served.location),
                    _served_subject(served),
                    tuple(problems),
                    CHECKS[check].hint,
                    served.variant,
                )
            )
    return findings, served_variants, unreached


def _variant_results(
    findings: list[Finding], served_variants: set[str], unreached: set[str]
) -> dict[str, str]:
    """The result of each variant: failed, passed, or why it did not apply."""
    failed = {finding.variant for finding in findings}
    results: dict[str, str] = {}
    for name in VARIANTS:
        if name in failed:
            results[name] = FAILED
        elif name in served_variants:
            results[name] = PASSED
        else:
            reason = (
                NO_CALL_REACHES_OPERATION if name in unreached else NOT_APPLICABLE[name]
            )
            results[name] = f"not applicable ({reason})"
    return results


def run(
    doc: dict,
    make_client: Callable[[Callable], Any],
    suite,
    calls_of: Callable[[dict], Iterator[Call]] | None = None,
    served_of: Callable[[dict], Iterator[Served]] | None = None,
    request_breaks_of: Callable | None = None,
) -> ConsumerRun:
    """Call the client for each example, validate each request that it sends, then
    serve each variant. `make_client` takes a transport and returns the client."""
    calls_of = calls if calls_of is None else calls_of
    served_of = variants if served_of is None else served_of
    request_breaks_of = (
        request_breaks if request_breaks_of is None else request_breaks_of
    )
    made = list(calls_of(doc))
    recorder, findings = _request_phase(
        doc, made, make_client, suite, request_breaks_of
    )
    served_findings, served_variants, unreached = _tolerance_phase(
        doc, made, make_client, suite, served_of
    )
    findings += served_findings
    return ConsumerRun(
        len({call.operation for call in made}),
        len(recorder.requests),
        findings,
        _variant_results(findings, served_variants, unreached),
    )
