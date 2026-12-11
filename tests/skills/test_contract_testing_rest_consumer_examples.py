"""The shared examples and the interface-only rule of the REST consumer tests.

`references/rest/consumer-tests.md` builds each response variant from an example
in the OpenAPI file, and asserts the interface of the client only. These tests
show that:

- each variant changes one thing in the example that it is built from, and a
  changed example in the spec changes the variant;
- a variant with no field to change in the spec is reported as not applicable;
- the provider conformance run and the consumer run read the same examples from
  the same file, and both pass on it;
- no consumer test file or fixture repeats the body of an example, and the scan
  that shows it finds a body in each form that a test could copy it; and
- the generated consumer test asserts no business value and no status code, and
  the scan that shows it fails a seeded-bad test of each kind.
"""

from __future__ import annotations

import ast
import json

import pytest
from contract_testing_conformance_evaluator import cases
from contract_testing_conformance_evaluator import run as run_conformance
from contract_testing_conformance_stub import CONFORMING, orders_provider, sender
from contract_testing_consumer_client import TOLERANT
from contract_testing_consumer_evaluator import (
    DOCUMENTED_ERROR,
    EXTRA_FIELD,
    NOT_APPLICABLE,
    NULL,
    OMITTED_OPTIONAL_FIELD,
    PASSED,
    UNKNOWN_ENUM_VALUE,
    UNLISTED_ENUM_VALUE,
    UNLISTED_FIELD,
    VARIANTS,
    calls,
    variants,
)
from contract_testing_consumer_support import (
    CONSUMER_FIXTURES,
    SAMPLE,
    SPEC,
    SUITE,
    TESTS_DIR,
    load_spec,
    run_mode,
    spec_with,
)
from contract_testing_lint_evaluator import iter_operations
from contract_testing_openapi import EXTRA_FIELD as EXTRA_FIELD_KIND
from contract_testing_openapi import example_values, json_media


def response_example(doc: dict, path: str, method: str, status: str) -> dict:
    response = doc["paths"][path][method]["responses"][status]
    return example_values(doc, json_media(doc, response))[0]


def order_schema(doc: dict) -> dict:
    return doc["components"]["schemas"]["Order"]


def changed_keys(example: dict, body: dict) -> set[str]:
    return {
        key
        for key in {*example, *body}
        if key not in example or key not in body or example[key] != body[key]
    }


# --- each variant changes one thing in its example ---------------------------


def test_the_extra_field_variant_adds_one_field_that_the_schema_does_not_name():
    doc = load_spec()
    for item in (v for v in variants(doc) if v.variant == EXTRA_FIELD):
        example = response_example(doc, item.path[1], item.path[2], str(item.status))
        assert changed_keys(example, item.body) == {UNLISTED_FIELD}
        assert UNLISTED_FIELD not in order_schema(doc)["properties"]


def test_the_unknown_enum_variant_replaces_one_value_with_a_value_the_enum_omits():
    doc = load_spec()
    enum = order_schema(doc)["properties"]["state"]["enum"]
    for item in (v for v in variants(doc) if v.variant == UNKNOWN_ENUM_VALUE):
        example = response_example(doc, item.path[1], item.path[2], str(item.status))
        assert changed_keys(example, item.body) == {"state"}
        assert item.body["state"] == UNLISTED_ENUM_VALUE
        assert UNLISTED_ENUM_VALUE not in enum


def test_the_omitted_optional_variant_drops_one_field_that_is_not_required():
    doc = load_spec()
    for item in (v for v in variants(doc) if v.variant == OMITTED_OPTIONAL_FIELD):
        example = response_example(doc, item.path[1], item.path[2], str(item.status))
        (dropped,) = set(example) - set(item.body)
        assert dropped not in order_schema(doc)["required"]
        assert changed_keys(example, item.body) == {dropped}


def test_the_null_variant_nulls_one_field_that_the_schema_marks_nullable():
    doc = load_spec()
    for item in (v for v in variants(doc) if v.variant == NULL):
        example = response_example(doc, item.path[1], item.path[2], str(item.status))
        (nulled,) = changed_keys(example, item.body)
        assert item.body[nulled] is None
        assert order_schema(doc)["properties"][nulled]["nullable"] is True


def test_the_documented_error_variant_serves_each_error_example_as_it_stands():
    doc = load_spec()
    served = [v for v in variants(doc) if v.variant == DOCUMENTED_ERROR]
    assert sorted(item.status for item in served) == [400, 404]
    for item in served:
        example = response_example(doc, item.path[1], item.path[2], str(item.status))
        assert item.body == example


def test_a_changed_example_in_the_spec_changes_the_variant_and_the_call():
    def change(doc):
        examples = doc["paths"]["/orders/{id}"]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["examples"]
        examples["existing"]["value"]["sku"] = "gadget"
        doc["paths"]["/orders/{id}"]["get"]["parameters"][0]["examples"]["existing"][
            "value"
        ] = "o-9"

    doc = spec_with(change)
    extra = [
        v
        for v in variants(doc)
        if v.variant == EXTRA_FIELD and v.operation.startswith("GET")
    ]
    assert [v.body["sku"] for v in extra] == ["gadget"]
    assert [c.params["id"] for c in calls(doc) if c.params] == ["o-9", "o-404"]


# --- a variant with no field to change is not applicable ----------------------


def make_enum_free(doc):
    del order_schema(doc)["properties"]["state"]["enum"]


def make_every_field_required(doc):
    order_schema(doc)["required"] += ["note", "state"]


def make_nothing_nullable(doc):
    del order_schema(doc)["properties"]["note"]["nullable"]


def drop_error_examples(doc):
    for path, method, status in (
        ("/orders", "post", "400"),
        ("/orders/{id}", "get", "404"),
    ):
        media = doc["paths"][path][method]["responses"][status]["content"][
            "application/json"
        ]
        del media["examples"]


@pytest.mark.parametrize(
    ("variant", "change"),
    [
        (UNKNOWN_ENUM_VALUE, make_enum_free),
        (OMITTED_OPTIONAL_FIELD, make_every_field_required),
        (NULL, make_nothing_nullable),
        (DOCUMENTED_ERROR, drop_error_examples),
    ],
)
def test_a_variant_with_no_field_to_change_reports_not_applicable_with_its_reason(
    variant, change
):
    result = run_mode(TOLERANT, doc=spec_with(change))
    assert result.variants[variant] == f"not applicable ({NOT_APPLICABLE[variant]})"
    assert {name for name in VARIANTS if result.variants[name] == PASSED} == (
        set(VARIANTS) - {variant}
    )
    assert result.passes


# --- one spec file for the provider and the consumer ---------------------------


def test_the_consumer_calls_are_the_example_requests_that_the_conformance_run_sends():
    doc = load_spec()
    conformance = list(cases(doc))
    assert [call.operation for call in calls(doc)] == [
        case.operation for case in conformance if case.kind != EXTRA_FIELD_KIND
    ]
    assert [json.dumps(call.body) for call in calls(doc) if call.body] == [
        case.request.body
        for case in conformance
        if case.request.body and case.kind != EXTRA_FIELD_KIND
    ]


def test_the_conformance_run_and_the_consumer_run_both_pass_on_the_one_spec_file():
    doc = load_spec()
    with orders_provider(CONFORMING) as provider:
        conformance = run_conformance(doc, sender(provider.base_url))
    assert conformance.passes
    assert conformance.extra_field_replay is None
    assert run_mode(TOLERANT, doc=doc).passes


def test_the_generated_sample_has_one_call_for_each_operation_of_the_spec():
    operations = {
        f"{path[2].upper()} {path[1]}" for path, _ in iter_operations(load_spec())
    }
    assert set(SUITE.CALLS) == operations


# --- no test file repeats an example body --------------------------------------


def example_bodies(doc: dict) -> list:
    """Each example of the spec that is an object or an array."""
    found = []
    for _, operation in iter_operations(doc):
        holders = [operation.get("requestBody", {})]
        holders += list(operation.get("responses", {}).values())
        for holder in holders:
            media = json_media(doc, holder)
            if media is not None:
                found += [
                    value
                    for value in example_values(doc, media)
                    if isinstance(value, (dict, list))
                ]
    return found


def repeated_bodies(source: str, bodies: list) -> list[str]:
    """How `source` repeats an example body: as a literal in the code, as a JSON
    string that parses to the body, or as the JSON text inside a longer string."""
    found = []
    texts = [
        text
        for body in bodies
        for text in (json.dumps(body), json.dumps(body, separators=(",", ":")))
    ]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Dict, ast.List)):
            try:
                value = ast.literal_eval(node)
            except ValueError:
                continue
            if value in bodies:
                found.append(f"literal at line {node.lineno}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(text in node.value for text in texts):
                found.append(f"JSON text at line {node.lineno}")
    return found


def consumer_files() -> list:
    """The consumer test files, their helpers, and the fixtures other than the spec."""
    files = sorted(TESTS_DIR.glob("*contract_testing*consumer*.py"))
    files += sorted(CONSUMER_FIXTURES.rglob("*.py"))
    return [path for path in files if path != SPEC]


def test_the_scan_covers_the_consumer_tests_the_helpers_and_the_generated_sample():
    names = {path.name for path in consumer_files()}
    assert {
        "test_contract_testing_rest_consumer.py",
        "test_contract_testing_rest_consumer_examples.py",
        "contract_testing_consumer_evaluator.py",
        "contract_testing_consumer_client.py",
        "contract_testing_consumer_support.py",
        SAMPLE.name,
    } <= names
    assert len(example_bodies(load_spec())) >= 5


def test_no_consumer_test_file_or_fixture_repeats_the_body_of_an_example():
    bodies = example_bodies(load_spec())
    repeats = {
        path.name: repeated_bodies(path.read_text(encoding="utf-8"), bodies)
        for path in consumer_files()
    }
    assert {name: found for name, found in repeats.items() if found} == {}


@pytest.mark.parametrize(
    "copy",
    [
        lambda body: f"EXPECTED = {body!r}\n",
        lambda body: f"EXPECTED = {json.dumps(body)!r}\n",
        lambda body: f"EXPECTED = {json.dumps(body, separators=(',', ':'))!r}\n",
        lambda body: f"MESSAGE = 'with body {json.dumps(body)} was sent'\n",
    ],
    ids=["dict-literal", "json-string", "compact-json-string", "json-inside-a-message"],
)
def test_the_scan_finds_a_body_that_a_test_copied_in_each_form(copy):
    bodies = example_bodies(load_spec())
    assert all(repeated_bodies(copy(body), bodies) for body in bodies)


def test_the_scan_passes_a_test_that_names_an_example_by_its_key():
    source = "EXAMPLE_KEY = 'existing'\nFIELDS = {'sku': 'a'}\nIDS = ['o-1']\n"
    assert repeated_bodies(source, example_bodies(load_spec())) == []


# --- the generated consumer test asserts the interface only ---------------------

# An assertion may check the type of what the client read, or whether a field is
# `None`. It may not compare a value, compute one, call anything but a type check,
# or read a status code.
TYPE_CHECKS = {"isinstance"}
STATUS_NAMES = {"status", "status_code"}
NON_COMPARISONS = (ast.Is, ast.IsNot)


def assertion_problems(source: str) -> list[str]:
    """Each way that an `assert` in `source` goes past the interface, as one line each."""
    problems = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Assert):
            continue
        for part in ast.walk(node.test):
            line = f"line {node.lineno}"
            if isinstance(part, ast.Compare) and not all(
                isinstance(op, NON_COMPARISONS) for op in part.ops
            ):
                problems.append(f"{line}: compares a value")
            elif isinstance(part, ast.BinOp):
                problems.append(f"{line}: computes a value")
            elif isinstance(part, ast.Attribute) and part.attr in STATUS_NAMES:
                problems.append(f"{line}: asserts a status code")
            elif isinstance(part, ast.Call) and not (
                isinstance(part.func, ast.Name) and part.func.id in TYPE_CHECKS
            ):
                problems.append(f"{line}: calls a function that is not a type check")
    return problems


def test_the_generated_sample_asserts_the_interface_only():
    source = SAMPLE.read_text(encoding="utf-8")
    asserts = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Assert)]
    assert len(asserts) >= 8
    assert assertion_problems(source) == []


@pytest.mark.parametrize(
    ("assertion", "expected"),
    [
        ("assert result.quantity * result.price == total", "line 1: computes a value"),
        ("assert result.quantity == total", "line 1: compares a value"),
        ("assert reply.status == 404", "line 1: asserts a status code"),
        ("assert reply.status_code", "line 1: asserts a status code"),
        ("assert total(order) is not None", "line 1: calls a function that is not"),
        ("assert isinstance(result, Order) and result.id != ''", "line 1: compares"),
    ],
    ids=[
        "business-value",
        "value-equality",
        "status-equality",
        "status-code-attribute",
        "business-function",
        "value-inside-a-type-check",
    ],
)
def test_the_scan_fails_a_generated_test_that_asserts_a_value_or_a_status_code(
    assertion, expected
):
    problems = assertion_problems(f"{assertion}\n")
    assert any(problem.startswith(expected) for problem in problems), problems


def test_the_scan_passes_a_type_check_and_a_null_check():
    source = "assert isinstance(order.id, str)\nassert order.note is None or isinstance(order.note, str)\n"
    assert assertion_problems(source) == []
