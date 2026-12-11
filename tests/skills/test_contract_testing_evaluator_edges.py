"""Edge cases of the two reference evaluators of the contract-testing skill.

The evaluators stand in for Spectral and `oasdiff` in the other tests, so each
case here is a place where the evaluator once disagreed with the tool it models:
a schema that two operations share, `properties: {}`, the JavaScript whitespace
set, an external or percent-encoded `$ref`, and the way JSON values print.
"""

from __future__ import annotations

import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest
from contract_testing_conformance_evaluator import cases
from contract_testing_diff_evaluator import (
    consumer_report,
    field_removed,
    operation_removed,
    parameter_removed,
    response_enum_value_removed,
    type_changed,
)
from contract_testing_fuzz_evaluator import boundary_probes, credential_probes
from contract_testing_lint_evaluator import (
    honored_exceptions,
    operation_bodies_have_examples,
    operations_list_error_responses,
    request_schemas_stay_open,
    required_fields_listed,
    response_schemas_closed,
)

EVALUATOR_DIR = Path(__file__).resolve().parent
JSON = "application/json"
EXCEPTION_KEY = "x-contract-testing-reject-unknown-fields"


def media(schema: dict, **extra) -> dict:
    return {"content": {JSON: {"schema": schema, **extra}}}


def doc(paths: dict | None = None, **components) -> dict:
    return {"openapi": "3.0.3", "paths": paths or {}, "components": components}


def get(responses: dict) -> dict:
    return {"get": {"responses": responses}}


def locations(findings) -> list[str]:
    return [finding.location for finding in findings]


# --- lint evaluator ------------------------------------------------------


def test_a_response_that_two_operations_share_gives_one_missing_example_finding():
    spec = doc(
        {
            "/a": get({"200": {"$ref": "#/components/responses/Ok"}}),
            "/b": get({"200": {"$ref": "#/components/responses/Ok"}}),
        },
        responses={"Ok": media({"type": "object"})},
    )

    assert locations(operation_bodies_have_examples(spec)) == [
        "#/components/responses/Ok/content/application~1json"
    ]


def test_a_request_body_that_two_operations_share_gives_one_missing_example_finding():
    shared = {"requestBody": {"$ref": "#/components/requestBodies/New"}}
    spec = doc(
        {"/a": {"post": shared}, "/b": {"post": shared}},
        requestBodies={"New": media({"type": "object"})},
    )

    assert len(operation_bodies_have_examples(spec)) == 1


def test_an_object_schema_with_empty_properties_needs_a_required_list():
    spec = doc(schemas={"A": {"type": "object", "properties": {}}})

    assert locations(required_fields_listed(spec)) == ["#/components/schemas/A"]


def test_an_operation_with_no_responses_key_is_not_flagged_for_error_responses():
    spec = doc({"/a": {"get": {}}, "/b": get({"200": {"description": "ok"}})})

    assert locations(operations_list_error_responses(spec)) == [
        "#/paths/~1b/get/responses"
    ]


def closed_request_schema(reason) -> dict:
    return doc(
        {
            "/a": {
                "post": {
                    "requestBody": media({"$ref": "#/components/schemas/A"}),
                    "responses": {},
                }
            }
        },
        schemas={
            "A": {
                "type": "object",
                "additionalProperties": False,
                EXCEPTION_KEY: {"reason": reason},
            }
        },
    )


@pytest.mark.parametrize(
    "reason",
    [
        pytest.param("\ufeff", id="byte-order-mark-is-javascript-white-space"),
    ],
)
def test_a_reason_of_javascript_white_space_is_unusable(reason):
    spec = closed_request_schema(reason)

    assert len(request_schemas_stay_open(spec)) == 1
    assert honored_exceptions(spec) == []


def test_a_reason_of_a_character_javascript_does_not_trim_is_usable():
    spec = closed_request_schema("\x1c")

    assert request_schemas_stay_open(spec) == []
    assert len(honored_exceptions(spec)) == 1


def test_an_external_ref_in_a_lint_rule_is_left_unresolved():
    spec = doc(
        {"/a": get({"200": media({"$ref": "common.json#/components/schemas/Err"})})}
    )

    assert response_schemas_closed(spec) == []


def test_a_percent_encoded_ref_resolves_to_the_decoded_name():
    spec = doc(
        {"/a": get({"200": media({"$ref": "#/components/schemas/Order%20Item"})})},
        schemas={"Order Item": {"type": "object"}},
    )

    assert locations(response_schemas_closed(spec)) == [
        "#/components/schemas/Order Item"
    ]


# --- diff evaluator ------------------------------------------------------


def with_response_schema(schema: dict, **components) -> dict:
    return doc({"/x": get({"200": media(schema)})}, **components)


def test_a_removed_field_is_located_where_it_sat_in_the_baseline():
    baseline = with_response_schema(
        {"$ref": "#/components/schemas/Order"},
        schemas={
            "Order": {
                "type": "object",
                "properties": {"sku": {"type": "string"}, "id": {"type": "string"}},
            }
        },
    )
    spec = with_response_schema(
        {"type": "object", "properties": {"id": {"type": "string"}}}
    )

    changes = field_removed(baseline, spec)

    assert [(c.name, c.location) for c in changes] == [
        ("sku", "#/components/schemas/Order")
    ]


def test_a_removed_enum_value_is_located_where_it_sat_in_the_baseline():
    baseline = with_response_schema(
        {
            "type": "object",
            "properties": {"status": {"$ref": "#/components/schemas/S"}},
        },
        schemas={"S": {"type": "string", "enum": ["open", "closed"]}},
    )
    spec = with_response_schema(
        {
            "type": "object",
            "properties": {"status": {"type": "string", "enum": ["open"]}},
        }
    )

    changes = response_enum_value_removed(baseline, spec)

    assert [(c.name, c.location) for c in changes] == [
        ("closed", "#/components/schemas/S")
    ]


def test_a_schema_first_reached_as_a_body_root_is_checked_again_under_a_property():
    baseline = doc(
        {
            "/a": get({"200": media({"$ref": "#/components/schemas/Item"})}),
            "/b": get({"200": media({"$ref": "#/components/schemas/Wrapper"})}),
        },
        schemas={
            "Item": {"type": "string"},
            "Wrapper": {
                "type": "object",
                "properties": {"item": {"$ref": "#/components/schemas/Item"}},
            },
        },
    )
    spec = {
        **baseline,
        "components": {
            "schemas": {
                **baseline["components"]["schemas"],
                "Item": {"type": "integer"},
            }
        },
    }

    changes = type_changed(baseline, spec)

    assert [(c.name, c.location) for c in changes] == [
        ("item", "#/components/schemas/Item")
    ]


ORDER_PROBE = """
import sys
sys.path.insert(0, sys.argv[1])
from contract_testing_diff_evaluator import field_removed

statuses = ["200", "201", "202", "400", "404", "500"]


def spec(with_field):
    props = {"keep": {"type": "string"}}
    return {"paths": {"/x": {"get": {"responses": {
        s: {"content": {"application/json": {"schema": {
            "type": "object",
            "properties": props | ({f"gone{s}": {"type": "string"}} if with_field else {}),
        }}}} for s in statuses}}}}}


print([c.name for c in field_removed(spec(True), spec(False))])
"""


def test_findings_come_in_the_same_order_whatever_the_hash_seed():
    outputs = {
        subprocess.run(
            [sys.executable, "-c", ORDER_PROBE, str(EVALUATOR_DIR)],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in range(8)
    }

    assert outputs == {
        "['gone200', 'gone201', 'gone202', 'gone400', 'gone404', 'gone500']\n"
    }


def test_a_call_list_that_names_an_operation_twice_uses_every_entry():
    pinned = doc(
        {
            "/orders": {
                "get": {
                    "parameters": [{"name": "expand", "in": "query"}],
                    "responses": {},
                }
            }
        }
    )
    latest = doc({"/orders": {"get": {"responses": {}}}})
    calls = [
        {"operation": "GET /orders", "parameters": []},
        {"operation": "GET /orders", "parameters": ["expand"]},
    ]

    found = consumer_report(pinned, latest, calls)

    assert [c.name for c in found.breaking] == ["expand"]


@pytest.mark.parametrize(
    ("old", "new", "name", "problem_part"),
    [
        pytest.param([True], [1], "true", "`true`", id="true-is-not-one"),
        pytest.param([1], [True], "1", "`1`", id="one-is-not-true"),
        pytest.param([None, "a"], ["a"], "null", "`null`", id="null-prints-as-null"),
        pytest.param(["a", "b"], ["a"], "b", "`b`", id="string-prints-bare"),
    ],
)
def test_an_enum_value_is_compared_by_type_and_printed_as_json(
    old, new, name, problem_part
):
    def side(values):
        return with_response_schema(
            {
                "type": "object",
                "properties": {"flag": {"type": "string", "enum": values}},
            }
        )

    changes = response_enum_value_removed(side(old), side(new))

    assert [c.name for c in changes] == [name]
    assert problem_part in changes[0].render()


def test_an_external_ref_is_not_compared_and_does_not_stop_the_diff():
    ref = {"$ref": "common.json#/components/schemas/Order"}
    baseline = doc(
        {
            "/x": get(
                {
                    "200": media(ref),
                    "404": media({"type": "object", "properties": {"a": {}}}),
                }
            )
        }
    )
    spec = doc({"/x": get({"200": media(ref), "404": media({"type": "object"})})})

    assert [c.name for c in field_removed(baseline, spec)] == ["a"]


def test_a_parameter_that_is_an_external_ref_is_not_compared():
    baseline = doc(
        {
            "/x": {
                "get": {
                    "parameters": [{"$ref": "common.json#/parameters/Page"}],
                    "responses": {},
                }
            }
        }
    )
    spec = doc({"/x": {"get": {"responses": {}}}})

    assert parameter_removed(baseline, spec) == []
    assert operation_removed(baseline, baseline) == []


def test_a_percent_encoded_ref_is_followed_by_the_diff():
    schemas = {
        "Order Item": {"type": "object", "properties": {"sku": {"type": "string"}}}
    }
    baseline = with_response_schema(
        {"$ref": "#/components/schemas/Order%20Item"}, schemas=schemas
    )
    spec = with_response_schema(
        {"$ref": "#/components/schemas/Order%20Item"},
        schemas={"Order Item": {"type": "object", "properties": {}}},
    )

    assert [c.name for c in field_removed(baseline, spec)] == ["sku"]


# --- request evaluators: how a parameter value prints in a URL -----------

#: A path value that holds `/` and `&`, a query value that holds `&` and `=`, and
#: a boolean query value: OpenAPI writes the boolean as `true`.
ITEMS_PATH = "/items/{id}"
HOSTILE_ID = "a/b&c"
HOSTILE_QUERY = "x&y=z"
ENCODED_URL = "/items/a%2Fb%26c?flag=true&q=x%26y%3Dz"


def items_doc() -> dict:
    parameters = [
        {"name": "id", "in": "path", "required": True, "example": HOSTILE_ID},
        {"name": "flag", "in": "query", "required": True, "example": True},
        {"name": "q", "in": "query", "required": True, "example": HOSTILE_QUERY},
    ]
    return {
        "openapi": "3.0.3",
        "security": [{"key": []}],
        "paths": {ITEMS_PATH: {"get": {"parameters": parameters, "responses": {}}}},
        "components": {
            "securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "K"}}
        },
    }


def test_the_conformance_request_prints_a_boolean_as_json_and_escapes_the_url():
    (case,) = cases(items_doc())

    assert case.request.path == ENCODED_URL


def test_the_fuzz_request_prints_a_boolean_as_json_and_escapes_the_url():
    schema_doc = items_doc()
    for parameter in schema_doc["paths"][ITEMS_PATH]["get"]["parameters"]:
        parameter["schema"] = {
            "type": "boolean" if parameter["name"] == "flag" else "string",
            "example": parameter.pop("example"),
        }

    first, *_ = credential_probes(schema_doc, (), random.Random(0))

    assert first.request.path == ENCODED_URL


def test_a_number_with_fractional_bounds_gets_a_value_inside_them():
    doc = {
        "openapi": "3.0.3",
        "paths": {
            "/prices": {
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {
                                        "rate": {
                                            "type": "number",
                                            "minimum": 0.1,
                                            "maximum": 0.9,
                                        },
                                        "count": {
                                            "type": "integer",
                                            "minimum": 0.5,
                                            "maximum": 3.2,
                                        },
                                        "other": {
                                            "type": "integer",
                                            "minimum": 1,
                                            "maximum": 5,
                                        },
                                    },
                                }
                            }
                        }
                    },
                    "responses": {},
                }
            }
        },
    }

    bodies = [
        json.loads(probe.request.body)
        for seed in range(20)
        for probe in boundary_probes(doc, (), random.Random(seed))
        if probe.kind == "boundary:other"
    ]

    assert bodies
    assert all(0.1 < body["rate"] < 0.9 for body in bodies)
    assert all(
        type(body["count"]) is int and 0.5 <= body["count"] <= 3.2 for body in bodies
    )
