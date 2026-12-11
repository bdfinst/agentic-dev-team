"""Shared setup of the REST consumer tests of the contract-testing skill.

The paths, the rows of the mutation table, the generated sample, and the two
assertions that every consumer test file uses: a seeded-bad client fails exactly
its check, and the compliant client passes.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from contract_testing_consumer_client import (
    CALLS_UNDEFINED_OPERATION,
    OMITS_REQUIRED_FIELD,
    REJECTS_ERROR_RESPONSE,
    REJECTS_EXTRA_RESPONSE_FIELD,
    REJECTS_NULL,
    REJECTS_UNKNOWN_ENUM_VALUE,
    REQUIRES_OPTIONAL_FIELD,
    SENDS_WRONG_TYPE,
    TOLERANT,
    OrdersClient,
)
from contract_testing_consumer_evaluator import (
    DOCUMENTED_ERROR,
    EXTRA_FIELD,
    NULL,
    OMITTED_OPTIONAL_FIELD,
    PASSED,
    REQUEST_BREAKS_SCHEMA,
    REQUEST_OPERATION_UNDEFINED,
    UNKNOWN_ENUM_VALUE,
    UNLISTED_ENUM_VALUE,
    UNLISTED_FIELD,
    VARIANTS,
    run,
    tolerance_check,
    variants,
)
from skill_doc_helpers import PLUGIN_ROOT, REPO_ROOT

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
CONSUMER_DOC = SKILL_DIR / "references" / "rest" / "consumer-tests.md"
PROVIDER_DOC = SKILL_DIR / "references" / "rest" / "provider-tests.md"
TOOL_STACKS = SKILL_DIR / "references" / "tool-stacks.md"
FIXTURES = REPO_ROOT / "tests" / "skills" / "fixtures" / "contract_testing"
CONSUMER_FIXTURES = FIXTURES / "rest-consumer"
SPEC = CONSUMER_FIXTURES / "orders.json"
SAMPLE = CONSUMER_FIXTURES / "generated" / "orders_consumer_checks.py"
TESTS_DIR = Path(__file__).resolve().parent
TOOL_TIMEOUT_SECONDS = 60

# The rows of the mutation table: the client mode that has the defect, the one
# check that must fail, and what its message must name.
ROWS = {
    OMITS_REQUIRED_FIELD: (REQUEST_BREAKS_SCHEMA, ["the required field `quantity`"]),
    SENDS_WRONG_TYPE: (
        REQUEST_BREAKS_SCHEMA,
        ["The field `quantity` is a string", "the schema asks for an integer"],
    ),
    CALLS_UNDEFINED_OPERATION: (REQUEST_OPERATION_UNDEFINED, ["`DELETE /orders/o-"]),
    REJECTS_EXTRA_RESPONSE_FIELD: (
        tolerance_check(EXTRA_FIELD),
        ["Variant `extra-field`", f"unknown field(s): {UNLISTED_FIELD}"],
    ),
    REJECTS_UNKNOWN_ENUM_VALUE: (
        tolerance_check(UNKNOWN_ENUM_VALUE),
        ["Variant `unknown-enum-value`", f"'{UNLISTED_ENUM_VALUE}' is not a valid"],
    ),
    REQUIRES_OPTIONAL_FIELD: (
        tolerance_check(OMITTED_OPTIONAL_FIELD),
        ["Variant `omitted-optional-field`", "`KeyError`"],
    ),
    REJECTS_NULL: (tolerance_check(NULL), ["Variant `null`", "`TypeError`"]),
    REJECTS_ERROR_RESPONSE: (
        tolerance_check(DOCUMENTED_ERROR),
        ["Variant `documented-error`", "`KeyError`"],
    ),
}
VARIANT_OF = {tolerance_check(name): name for name in VARIANTS}


def load_suite():
    spec = importlib.util.spec_from_file_location("orders_consumer_checks", SAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SUITE = load_suite()


def load_spec() -> dict:
    return json.loads(SPEC.read_text(encoding="utf-8"))


def spec_with(change) -> dict:
    doc = load_spec()
    change(doc)
    return doc


def client_of(mode: str):
    return lambda send: OrdersClient(send, mode)


def run_mode(mode: str, doc=None, **overrides):
    return run(load_spec() if doc is None else doc, client_of(mode), SUITE, **overrides)


def assert_seeded_bad_client_fails_only_its_check(mode, check, names, **overrides):
    result = run_mode(mode, **overrides)
    assert {finding.check for finding in result.findings} == {check}
    assert not result.passes
    for finding in result.findings:
        message = finding.render()
        assert "\n" not in message
        assert message.count("Fix:") == 1
        for name in names:
            assert name in message
    failed = {name for name, result in result.variants.items() if result != PASSED}
    assert failed <= {VARIANT_OF.get(check)}


def assert_compliant_client_passes(**overrides):
    result = run_mode(TOLERANT, **overrides)
    assert result.findings == []
    assert result.operations > 0
    assert result.requests > 0
    assert list(result.variants) == list(VARIANTS)
    assert set(result.variants.values()) == {PASSED}


def served(doc: dict, variant: str) -> list:
    return [item for item in variants(doc) if item.variant == variant]
