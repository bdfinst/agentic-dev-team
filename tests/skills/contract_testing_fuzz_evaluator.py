"""A reference evaluator for the checks in `references/rest/fuzz-tests.md`.

It reads a JSON OpenAPI document, builds the requests of each check from a seed,
sends each one through a `send` function, and judges the status that comes back. The tests use it two ways: to show that each check fails its
seeded-bad provider, and as the oracle that the real fuzz tool must agree with.

The three checks are one `CheckSpec` each. A `CheckSpec` holds the requests it
sends (`probes`) and the rule that fails one answer (`fails`), so a test can
replace either one and see a test fail.

The seed drives the one source of randomness, a `random.Random` for each check
(`rng_for`). It chooses the valid values that a request holds outside the bound or
the fault that the request tests. One seed gives one set of requests; another seed
gives another. The bound and the fault never depend on the seed, so the findings
do not either.
"""

from __future__ import annotations

import json
import math
import random
import string
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple

from contract_testing_lint_evaluator import _operations, _resolve, pointer
from contract_testing_openapi_text import path_segment, query_string

MALFORMED = "malformed-request-server-error"
BOUNDARY = "boundary-request-rejected"
CREDENTIALS = "credential-status-undocumented"

JSON = "application/json"
INVALID_CREDENTIAL = "invalid-credential"
NOT_APPLICABLE = "not applicable"
APPLICABLE = "applicable"

FUZZ_COMMAND = (
    "schemathesis run <spec> --url <base-url> --phases coverage,fuzzing "
    "--checks all --seed <seed> --generation-database none --max-examples 50"
)


class Request(NamedTuple):
    method: str
    path: str
    headers: tuple[tuple[str, str], ...]
    body: str | None


class Probe(NamedTuple):
    """One request, the operation it exercises, and what the test knows about it."""

    request: Request
    operation: str
    location: str
    kind: str
    credentials: str
    documented: tuple[str, ...]


class Finding(NamedTuple):
    check: str
    location: str
    probe: Probe
    status: int
    hint: str

    def render(self) -> str:
        request = self.probe.request
        shown = f"`{request.method} {request.path}`"
        if request.body is not None:
            shown += f" with body `{request.body}`"
        if self.probe.credentials != "valid":
            shown += f" and {self.probe.credentials} credentials"
        return (
            f"{self.check} {self.location} Request {shown} "
            f"returned status `{self.status}`. Fix: {self.hint}"
        )


class CheckSpec(NamedTuple):
    name: str
    requirement: str
    hint: str
    probes: Callable[
        [dict, tuple[tuple[str, str], ...], random.Random], Iterator[Probe]
    ]
    fails: Callable[[Probe, int], bool]


class FuzzRun(NamedTuple):
    seed: int
    requests: int
    findings: list[Finding]
    credential_check: str

    @property
    def passes(self) -> bool:
        return not self.findings

    def lines(self) -> list[str]:
        lines = [finding.render() for finding in self.findings]
        lines += [f"requests: {self.requests}", f"seed: {self.seed}"]
        if self.findings:
            lines.append(f"replay: {replay_command(self.seed)}")
        if self.credential_check == NOT_APPLICABLE:
            lines.append(
                "credential check: not applicable "
                "(no operation has a security requirement)"
            )
        return lines


def replay_command(seed: int) -> str:
    return FUZZ_COMMAND.replace("<seed>", str(seed))


def rng_for(seed: int, check: str) -> random.Random:
    """The generator of one check. Each check has its own, so a check's requests
    do not change when another check is added or left out."""
    return random.Random(f"{seed}:{check}")


# --- reading the spec ----------------------------------------------------


def _schema(doc: dict, node: Any, path: tuple[str, ...]) -> dict:
    return _resolve(doc, node, path)[0]


def _body_schema(doc: dict, operation: dict, op_path: tuple[str, ...]) -> dict | None:
    body = _schema(doc, operation.get("requestBody", {}), (*op_path, "requestBody"))
    media = body.get("content", {}).get(JSON)
    if media is None or "schema" not in media:
        return None
    return _schema(doc, media["schema"], ())


def _properties(doc: dict, schema: dict) -> dict[str, dict]:
    return {
        name: _schema(doc, prop, ())
        for name, prop in schema.get("properties", {}).items()
    }


def _interior(
    low: int | None, high: int | None, fallback: int, rng: random.Random
) -> int:
    if low is not None and high is not None:
        if high - low < 2:
            return (low + high) // 2
        return rng.randint(low + 1, high - 1)
    if low is not None:
        return low
    if high is not None:
        return high
    return fallback


def _interior_number(schema: dict, rng: random.Random) -> int | float:
    """A value of a `number` or `integer` schema, away from its bounds when it has
    two. A `number` with a fractional bound gets a float inside the bounds; an
    `integer` gets a whole number inside them."""
    low, high = schema.get("minimum"), schema.get("maximum")
    if schema.get("type") == "integer":
        low = None if low is None else math.ceil(low)
        high = None if high is None else math.floor(high)
        return _interior(low, high, 1, rng)
    if (
        low is not None
        and high is not None
        and not (isinstance(low, int) and isinstance(high, int))
    ):
        return low + (high - low) * rng.uniform(0.25, 0.75)
    return _interior(low, high, 1, rng)


def _valid_value(schema: dict, rng: random.Random) -> Any:
    """A value that follows `schema`, away from its bounds when it has two, and
    drawn from `rng`."""
    if "enum" in schema:
        return schema["enum"][0]
    if "example" in schema:
        return schema["example"]
    kind = schema.get("type")
    if kind in ("integer", "number"):
        return _interior_number(schema, rng)
    if kind == "string":
        length = _interior(schema.get("minLength"), schema.get("maxLength"), 1, rng)
        return "".join(rng.choices(string.ascii_lowercase, k=max(length, 1)))
    if kind == "boolean":
        return True
    if kind == "array":
        return []
    return {}


def _valid_body(doc: dict, schema: dict, rng: random.Random) -> dict:
    return {
        name: _valid_value(prop, rng) for name, prop in _properties(doc, schema).items()
    }


def _documented(operation: dict) -> tuple[str, ...]:
    return tuple(str(key).upper() for key in operation.get("responses", {}))


def _is_secured(doc: dict, operation: dict) -> bool:
    requirements = operation.get("security", doc.get("security", []))
    return bool(requirements) and all(requirements)


def _credential_headers(doc: dict, operation: dict) -> list[str]:
    """The headers that carry the credentials the operation asks for."""
    schemes = doc.get("components", {}).get("securitySchemes", {})
    names = []
    for requirement in operation.get("security", doc.get("security", [])):
        for scheme_name in requirement:
            scheme = schemes.get(scheme_name, {})
            if scheme.get("type") == "apiKey" and scheme.get("in") == "header":
                names.append(scheme["name"])
            elif scheme.get("type") in ("http", "oauth2", "openIdConnect"):
                names.append("Authorization")
    return names


class _Operation(NamedTuple):
    method: str
    url: str
    path: str
    location: str
    operation: dict
    doc: dict

    @property
    def label(self) -> str:
        return f"{self.method} {self.url}"

    def body_schema(self) -> dict | None:
        return _body_schema(self.doc, self.operation, ())

    def request(
        self,
        headers: tuple[tuple[str, str], ...],
        body: Any = None,
        raw_body: str | None = None,
    ) -> Request:
        if raw_body is None and body is not None:
            raw_body = json.dumps(body)
        if raw_body is not None:
            headers = (("Content-Type", JSON), *headers)
        return Request(self.method, self.path, headers, raw_body)


def _operations_of(doc: dict, rng: random.Random) -> Iterator[_Operation]:
    for (_, url, method), operation in _operations(doc):
        path = url
        parameters = [
            _schema(doc, parameter, ()) for parameter in operation.get("parameters", [])
        ]
        for parameter in parameters:
            if parameter.get("in") == "path":
                value = _valid_value(parameter.get("schema", {}), rng)
                path = path.replace("{" + parameter["name"] + "}", path_segment(value))
        queries = {
            parameter["name"]: _valid_value(parameter.get("schema", {}), rng)
            for parameter in parameters
            if parameter.get("in") == "query" and parameter.get("required")
        }
        if queries:
            path += "?" + query_string(queries)
        yield _Operation(
            method.upper(),
            url,
            path,
            pointer("paths", url, method),
            operation,
            doc,
        )


def _probe(
    op: _Operation, request: Request, kind: str, credentials: str = "valid"
) -> Probe:
    return Probe(
        request,
        op.label,
        op.location,
        kind,
        credentials,
        _documented(op.operation),
    )


# --- the requests of each check -----------------------------------------


def _wrong_type_value(schema: dict) -> Any:
    return "not-a-number" if schema.get("type") in ("integer", "number") else 123


def _malformed_bodies(
    doc: dict, schema: dict, rng: random.Random
) -> Iterator[tuple[str, dict]]:
    """Each kind of malformed request body, as the arguments of `Request`."""
    valid = _valid_body(doc, schema, rng)
    yield "not-json", {"raw_body": "{not json"}
    yield "not-an-object", {"raw_body": "[]"}
    for name in schema.get("required", []):
        yield (
            "missing-required-field",
            {"body": {k: v for k, v in valid.items() if k != name}},
        )
    for name, prop in _properties(doc, schema).items():
        yield "wrong-type", {"body": {**valid, name: _wrong_type_value(prop)}}
        if "maximum" in prop:
            yield "above-maximum", {"body": {**valid, name: prop["maximum"] + 1}}
        if "minimum" in prop:
            yield "below-minimum", {"body": {**valid, name: prop["minimum"] - 1}}
        if "maxLength" in prop:
            too_long = "a" * (prop["maxLength"] + 1)
            yield "too-long", {"body": {**valid, name: too_long}}
        if prop.get("minLength", 0) > 0:
            too_short = "a" * (prop["minLength"] - 1)
            yield "too-short", {"body": {**valid, name: too_short}}


def malformed_probes(
    doc: dict, headers: tuple[tuple[str, str], ...], rng: random.Random
) -> Iterator[Probe]:
    for op in _operations_of(doc, rng):
        schema = op.body_schema()
        if schema is None:
            continue
        for kind, arguments in _malformed_bodies(doc, schema, rng):
            yield _probe(op, op.request(headers, **arguments), kind)


def boundary_probes(
    doc: dict, headers: tuple[tuple[str, str], ...], rng: random.Random
) -> Iterator[Probe]:
    for op in _operations_of(doc, rng):
        schema = op.body_schema()
        if schema is None:
            continue
        valid = _valid_body(doc, schema, rng)
        for name, prop in _properties(doc, schema).items():
            values = []
            if prop.get("type") in ("integer", "number"):
                values = [prop.get("minimum"), prop.get("maximum")]
            elif prop.get("type") == "string":
                values = [
                    "a" * prop["minLength"] if "minLength" in prop else None,
                    "a" * prop["maxLength"] if "maxLength" in prop else None,
                ]
            for value in values:
                if value is not None:
                    yield _probe(
                        op,
                        op.request(headers, body={**valid, name: value}),
                        f"boundary:{name}",
                    )


def credential_probes(
    doc: dict, headers: tuple[tuple[str, str], ...], rng: random.Random
) -> Iterator[Probe]:
    for op in _operations_of(doc, rng):
        if not _is_secured(doc, op.operation):
            continue
        schema = op.body_schema()
        body = _valid_body(doc, schema, rng) if schema is not None else None
        yield _probe(op, op.request((), body), "missing-credentials", "no")
        invalid = tuple(
            (name, INVALID_CREDENTIAL)
            for name in _credential_headers(doc, op.operation)
        )
        if invalid:
            yield _probe(
                op, op.request(invalid, body), "invalid-credentials", "invalid"
            )


def _is_server_error(_probe: Probe, status: int) -> bool:
    return status >= 500


def _is_not_accepted(_probe: Probe, status: int) -> bool:
    return not 200 <= status < 300


def _is_undocumented(probe: Probe, status: int) -> bool:
    return not {str(status), f"{status // 100}XX", "DEFAULT"} & set(probe.documented)


CHECKS: dict[str, CheckSpec] = {
    spec.name: spec
    for spec in (
        CheckSpec(
            MALFORMED,
            "P-7",
            "return a 4xx status for a malformed request, not a 5xx status.",
            malformed_probes,
            _is_server_error,
        ),
        CheckSpec(
            BOUNDARY,
            "P-8",
            "accept a request whose value is at a documented minimum or maximum.",
            boundary_probes,
            _is_not_accepted,
        ),
        CheckSpec(
            CREDENTIALS,
            "P-9",
            "return a status that the operation documents for missing or invalid credentials.",
            credential_probes,
            _is_undocumented,
        ),
    )
}


def has_secured_operation(doc: dict) -> bool:
    rng = random.Random(
        0
    )  # the values are not read, only the security of each operation
    return any(_is_secured(doc, op.operation) for op in _operations_of(doc, rng))


def run(
    doc: dict,
    send: Callable[[Request], int],
    seed: int,
    credentials: tuple[tuple[str, str], ...] = (),
    checks: dict[str, CheckSpec] | None = None,
) -> FuzzRun:
    """Send the requests of each check and judge each answer. `credentials` are the
    headers of a valid credential: the malformed and boundary requests carry them.
    The requests come from `seed`: one seed, one set of requests."""
    checks = CHECKS if checks is None else checks
    sent = 0
    findings = []
    for check in checks.values():
        for probe in check.probes(doc, credentials, rng_for(seed, check.name)):
            status = send(probe.request)
            sent += 1
            if check.fails(probe, status):
                findings.append(
                    Finding(check.name, probe.location, probe, status, check.hint)
                )
    return FuzzRun(
        seed,
        sent,
        findings,
        APPLICABLE if has_secured_operation(doc) else NOT_APPLICABLE,
    )
