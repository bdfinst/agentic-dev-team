"""The REST consumer tests of the contract-testing skill.

`references/rest/consumer-tests.md` defines two request checks and five tolerance
checks. These tests show that:

- a reference evaluator fails each seeded-bad client on exactly its own check, and
  its message names the break or the variant;
- a compliant client passes, with a non-zero count of operations and five variant
  results;
- each check can fail: a validator that never fires or always fires, a run with no
  calls or no variants, and a client that loses fields on a variant, make the
  matching test fail;
- the variants are built from the examples in the spec file, the provider
  conformance run and the consumer run read the same file, and no consumer test
  file repeats the body of an example;
- the generated consumer test asserts the interface only: no business value and no
  status code; and
- the documented checks, variants, mutation rows, report examples, and tools match
  the evaluator, the client modes, and the tool-stacks table, and the real request
  validation tool agrees with the evaluator.

The real-tool tests skip when the tool is absent and `CI` is unset. With `CI` set
and the tool absent, they fail.
"""

from __future__ import annotations

import json

import pytest
from contract_testing_conformance_evaluator import Request
from contract_testing_consumer_client import (
    MODES,
    OMITS_REQUIRED_FIELD,
    REJECTS_NULL,
    REJECTS_UNKNOWN_ENUM_VALUE,
    TOLERANT,
    Order,
    OrdersClient,
)
from contract_testing_consumer_evaluator import (
    CHECKS,
    NULL,
    PASSED,
    REQUEST_BREAKS_SCHEMA,
    REQUEST_OPERATION_UNDEFINED,
    UNKNOWN_ENUM_VALUE,
    UNLISTED_ENUM_VALUE,
    VARIANTS,
    calls,
    request_breaks,
    run,
    tolerance_check,
)
from contract_testing_consumer_support import (
    ROWS,
    SUITE,
    assert_compliant_client_passes,
    assert_seeded_bad_client_fails_only_its_check,
    load_spec,
    run_mode,
    spec_with,
)

# --- the clients and the fixture ---------------------------------------------


def test_every_client_mode_is_the_tolerant_one_or_backs_a_mutation_row():
    assert {TOLERANT, *ROWS} == set(MODES)


def test_every_check_has_a_seeded_bad_client():
    assert {check for check, _ in ROWS.values()} == set(CHECKS)


def test_the_variants_are_the_five_that_the_requirements_name():
    assert [CHECKS[tolerance_check(name)].requirement for name in VARIANTS] == [
        "C-3",
        "C-4",
        "C-5",
        "C-5",
        "C-6",
    ]


# --- a seeded-bad client fails exactly its check -----------------------------


@pytest.mark.parametrize("mode", ROWS)
def test_each_seeded_bad_client_fails_exactly_its_check_and_names_the_break(mode):
    check, names = ROWS[mode]
    assert_seeded_bad_client_fails_only_its_check(mode, check, names)


# An oracle that does not share code with the evaluator: the full first message.
LITERAL_FIRST_FINDINGS = {
    OMITS_REQUIRED_FIELD: (
        "request-breaks-schema #/paths/~1orders/post/requestBody "
        'Request `POST /orders` with body `{"sku": "widget"}`. '
        "The body is missing the required field `quantity`. "
        "Fix: send a request body that matches the request schema in the spec."
    ),
    REJECTS_UNKNOWN_ENUM_VALUE: (
        "client-rejects-unknown-enum-value #/paths/~1orders/post/responses/201 "
        "Variant `unknown-enum-value` of `POST /orders` served status `201` with "
        'body `{"id": "o-1", "sku": "widget", "quantity": 2, "note": "gift wrap", '
        '"state": "unlisted-value"}`. '
        "The client raised `ValueError`: 'unlisted-value' is not a valid OrderStatus. "
        "Fix: accept an enumerated value that the spec does not list, "
        "and keep the other fields."
    ),
}


@pytest.mark.parametrize("mode", LITERAL_FIRST_FINDINGS)
def test_a_failure_reads_exactly_as_the_literal_oracle_says(mode):
    assert run_mode(mode).lines()[0] == LITERAL_FIRST_FINDINGS[mode]


def test_a_failed_variant_is_the_only_failed_result_of_its_run():
    result = run_mode(REJECTS_NULL)
    assert result.variants == {
        **{name: PASSED for name in VARIANTS},
        NULL: "failed",
    }


# --- a compliant client passes -----------------------------------------------


def test_a_compliant_client_passes_with_a_non_zero_count_and_five_variant_results():
    assert_compliant_client_passes()


def test_a_compliant_report_lists_the_counts_and_the_five_results_and_nothing_else():
    assert run_mode(TOLERANT).lines() == [
        "operations: 2",
        "requests: 3",
        *(f"variant {name}: passed" for name in VARIANTS),
    ]


# --- each check can fail -------------------------------------------------------


def never_fires(_doc, _request):
    return []


def always_fires(_doc, _request):
    return [(REQUEST_BREAKS_SCHEMA, ("paths",), ["A problem."])]


def no_calls(_doc):
    return iter(())


def no_variants(_doc):
    return iter(())


REQUEST_CHECKS = {REQUEST_BREAKS_SCHEMA, REQUEST_OPERATION_UNDEFINED}
REQUEST_ROWS = [mode for mode, (check, _) in ROWS.items() if check in REQUEST_CHECKS]
TOLERANCE_ROWS = [mode for mode in ROWS if mode not in REQUEST_ROWS]


@pytest.mark.parametrize("mode", REQUEST_ROWS)
def test_a_validator_that_never_fires_fails_the_seeded_bad_request_test(mode):
    check, names = ROWS[mode]
    with pytest.raises(AssertionError):
        assert_seeded_bad_client_fails_only_its_check(
            mode, check, names, request_breaks_of=never_fires
        )


def test_a_validator_that_always_fires_fails_the_compliant_client_test():
    with pytest.raises(AssertionError):
        assert_compliant_client_passes(request_breaks_of=always_fires)


@pytest.mark.parametrize("mode", TOLERANCE_ROWS)
def test_a_run_that_serves_no_variant_fails_the_seeded_bad_tolerance_test(mode):
    check, names = ROWS[mode]
    with pytest.raises(AssertionError):
        assert_seeded_bad_client_fails_only_its_check(
            mode, check, names, served_of=no_variants
        )


def test_a_run_that_serves_no_variant_fails_the_compliant_client_test_by_result():
    with pytest.raises(AssertionError):
        assert_compliant_client_passes(served_of=no_variants)


def test_a_run_that_calls_nothing_fails_the_compliant_client_test_by_count():
    with pytest.raises(AssertionError):
        assert_compliant_client_passes(calls_of=no_calls)


def test_a_run_that_calls_nothing_does_not_pass():
    assert not run_mode(TOLERANT, calls_of=no_calls).passes


class LosesFieldsOnUnlistedState(OrdersClient):
    """Reads an unlisted state without raising, and returns an order with no fields."""

    def _read(self, status, body):
        if body.get("state") == UNLISTED_ENUM_VALUE:
            return Order(None, None, None, None, None)
        return super()._read(status, body)


def test_a_client_that_loses_the_other_fields_fails_the_interface_check():
    result = run(load_spec(), lambda send: LosesFieldsOnUnlistedState(send), SUITE)
    assert {finding.check for finding in result.findings} == {
        tolerance_check(UNKNOWN_ENUM_VALUE)
    }
    assert all(
        "The client's result fails the interface check: the id is not a string."
        in finding.render()
        for finding in result.findings
    )


# --- what a request must match -------------------------------------------------


def body_of_first_example(doc: dict) -> dict:
    return next(call.body for call in calls(doc) if call.body is not None)


def post(doc: dict, body) -> Request:
    return Request("POST", "/orders", (), None if body is None else json.dumps(body))


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda body: body, []),
        (lambda body: {**body, "giftWrap": True}, []),
        (
            lambda body: {"sku": body["sku"]},
            ["The body is missing the required field `quantity`."],
        ),
        (
            lambda body: {**body, "quantity": 2.5},
            ["The field `quantity` is a number, and the schema asks for an integer."],
        ),
        (
            lambda body: {**body, "sku": None},
            ["The field `sku` is null, and the schema does not allow null."],
        ),
        (None, ["The request has no body, and the spec asks for one."]),
    ],
    ids=[
        "valid",
        "extra-field-on-an-open-schema",
        "missing-required-field",
        "wrong-type",
        "null-in-a-field-that-is-not-nullable",
        "no-body",
    ],
)
def test_a_request_body_is_judged_by_the_request_schema(mutate, expected):
    doc = load_spec()
    body = None if mutate is None else mutate(body_of_first_example(doc))
    problems = [
        p for _, _, found in request_breaks(doc, post(doc, body)) for p in found
    ]
    assert problems == expected


def test_a_closed_request_schema_flags_an_extra_field():
    def close(doc):
        doc["components"]["schemas"]["NewOrder"]["additionalProperties"] = False

    doc = spec_with(close)
    body = {**body_of_first_example(doc), "giftWrap": True}
    ((check, _, problems),) = request_breaks(doc, post(doc, body))
    assert (check, problems) == (
        REQUEST_BREAKS_SCHEMA,
        ["The body has an undocumented field `giftWrap`."],
    )


@pytest.mark.parametrize(
    ("method", "path", "defined"),
    [
        ("GET", "/orders/o-1", True),
        ("GET", "/orders/o-1?expand=items", True),
        ("DELETE", "/orders/o-1", False),
        ("GET", "/orders/o-1/items", False),
        ("GET", "/nothing", False),
        ("POST", "/orders/o-1", False),
    ],
)
def test_an_operation_is_defined_by_its_method_and_its_path_template(
    method, path, defined
):
    findings = request_breaks(load_spec(), Request(method, path, (), None))
    assert [check for check, _, _ in findings] == (
        [] if defined else [REQUEST_OPERATION_UNDEFINED]
    )
