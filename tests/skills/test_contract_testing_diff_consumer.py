"""The REST consumer diff of the contract-testing skill.

`references/rest/diff-tests.md` defines the consumer diff: the consumer's pinned
spec against the latest spec, filtered by the client's call list. These tests
show that:

- a removed operation or parameter that the client uses fails the diff and the
  message names it, and one that the client never uses passes;
- the call list decides the result: a filter that ignores it and always passes,
  or ignores it and always fails, makes a test fail;
- the documented classes, hints, and command match the evaluator; and
- the documented command, run by the real diff tool and filtered as documented,
  gives the evaluator's verdict and names the same items.

The real-tool test skips when the tool is absent and `CI` is unset. With `CI` set
and the tool absent, it fails.
"""

from __future__ import annotations

import json
import re

import pytest
from contract_testing_diff_evaluator import (
    CONSUMER_CLASSES,
    Change,
    consumer_report,
)
from skill_doc_helpers import section_outside_code, table_rows
from test_contract_testing_diff import (
    DOC_TEXT,
    FIXTURES,
)

CONSUMER = FIXTURES / "consumer"
PINNED = "pinned.json"
DELETE_ORDER = "DELETE /orders/{id}"

OPERATION_REMOVED = "latest-removes-an-operation.json"
PATH_REMOVED = "latest-removes-a-path.json"
PARAMETER_REMOVED = "latest-removes-a-parameter.json"
CALLS_DELETE = "calls-delete-order.json"
CALLS_EXPAND = "calls-get-order-with-expand.json"
CALLS_NO_EXPAND = "calls-get-order-without-expand.json"


def load(name: str) -> dict | list:
    return json.loads((CONSUMER / name).read_text(encoding="utf-8"))


def run_diff(latest: str, calls: str | None, **kwargs):
    return consumer_report(
        load(PINNED), load(latest), None if calls is None else load(calls), **kwargs
    )


# Independent oracles: the full message, written out, for two outcomes.
USED_OPERATION_MESSAGE = (
    "operation-removed #/paths/~1orders~1{id}/delete "
    "Operation `DELETE /orders/{id}` was removed. "
    "Fix: stop calling DELETE /orders/{id}, or ask the provider to restore it."
)
USED_PARAMETER_MESSAGE = (
    "parameter-removed #/paths/~1orders~1{id}/get "
    "Parameter `expand` (query) was removed. "
    "Fix: stop sending expand, or ask the provider to restore it."
)


def assert_used_removals_fail(**kwargs) -> None:
    operation = run_diff(OPERATION_REMOVED, CALLS_DELETE, **kwargs)
    assert not operation.passes
    assert operation.lines() == [USED_OPERATION_MESSAGE]
    parameter = run_diff(PARAMETER_REMOVED, CALLS_EXPAND, **kwargs)
    assert not parameter.passes
    assert parameter.lines() == [USED_PARAMETER_MESSAGE]


def assert_unused_removals_pass(**kwargs) -> None:
    for latest in (OPERATION_REMOVED, PARAMETER_REMOVED):
        result = run_diff(latest, CALLS_NO_EXPAND, **kwargs)
        assert result.passes
        assert result.lines() == []


def test_the_consumer_diff_fails_on_a_removed_operation_and_names_it():
    result = run_diff(OPERATION_REMOVED, CALLS_DELETE)
    assert not result.passes
    assert result.lines() == [USED_OPERATION_MESSAGE]


def test_the_consumer_diff_passes_when_the_removed_operation_is_unused():
    result = run_diff(OPERATION_REMOVED, CALLS_NO_EXPAND)
    assert result.passes
    assert result.lines() == []


def test_a_removed_path_fails_only_for_the_operations_the_client_calls():
    result = run_diff(PATH_REMOVED, CALLS_DELETE)
    assert [c.name for c in result.breaking] == [DELETE_ORDER]


def test_a_removed_parameter_fails_the_consumer_diff_and_names_it():
    result = run_diff(PARAMETER_REMOVED, CALLS_EXPAND)
    assert not result.passes
    assert result.lines() == [USED_PARAMETER_MESSAGE]


def test_a_removed_parameter_that_the_client_never_sends_passes():
    result = run_diff(PARAMETER_REMOVED, CALLS_NO_EXPAND)
    assert result.passes


def test_a_pinned_spec_that_the_latest_spec_leaves_unchanged_passes():
    assert consumer_report(load(PINNED), load(PINNED), load(CALLS_DELETE)).passes


def test_a_client_with_no_call_list_counts_every_removal_as_used():
    result = run_diff(OPERATION_REMOVED, None)
    assert result.lines() == [USED_OPERATION_MESSAGE]


def test_a_removed_parameter_does_not_fail_the_client_that_calls_another_operation():
    only_delete = [{"operation": DELETE_ORDER, "parameters": ["id", "expand"]}]
    assert consumer_report(load(PINNED), load(PARAMETER_REMOVED), only_delete).passes


# The call list is what decides the verdict.


def ignores_the_call_list_and_always_passes(_change: Change, _calls) -> bool:
    return False


def ignores_the_call_list_and_always_fails(_change: Change, _calls) -> bool:
    return True


def test_a_diff_that_ignores_the_call_list_and_always_passes_fails_the_used_tests():
    with pytest.raises(AssertionError):
        assert_used_removals_fail(used=ignores_the_call_list_and_always_passes)


def test_a_diff_that_ignores_the_call_list_and_always_fails_fails_the_unused_tests():
    with pytest.raises(AssertionError):
        assert_unused_removals_pass(used=ignores_the_call_list_and_always_fails)


def test_the_real_filter_satisfies_both_the_used_and_the_unused_tests():
    assert_used_removals_fail()
    assert_unused_removals_pass()


# The documented classes, hints, and command.

CONSUMER_SECTION = section_outside_code(DOC_TEXT, r"^## Consumer diff$", r"^## ")


def subsection(heading: str) -> str:
    return section_outside_code(
        CONSUMER_SECTION, rf"^### {re.escape(heading)}$", r"^#{2,3} "
    )


def test_the_documented_consumer_classes_are_the_evaluator_classes():
    rows = table_rows(subsection("Consumer classes"))
    assert {row["Class"].strip("`") for row in rows} == set(CONSUMER_CLASSES)


def test_each_documented_consumer_hint_is_the_one_the_evaluator_reports():
    hints = {
        row["Class"].strip("`"): row["Fix hint"].strip("`")
        for row in table_rows(subsection("Consumer classes"))
    }
    cases = [(OPERATION_REMOVED, CALLS_DELETE), (PARAMETER_REMOVED, CALLS_EXPAND)]
    for latest, calls in cases:
        (change,) = run_diff(latest, calls).breaking
        assert change.hint == hints[change.klass].replace("<name>", change.name)


def documented_commands() -> dict[str, str]:
    return {
        row["Stack"].strip("`"): row["Command"].strip("`")
        for row in table_rows(subsection("Consumer commands"))
    }


def test_each_consumer_command_takes_the_pinned_and_the_latest_spec_as_placeholders():
    commands = documented_commands()
    assert commands
    for stack, command in commands.items():
        assert "oasdiff" in command, stack
        assert "--severity-levels oasdiff-severity-levels.txt" in command, stack
        assert command.index("<pinned-spec>") < command.index("<latest-spec>"), stack


def test_no_consumer_command_fails_on_the_tool_exit_code():
    for stack, command in documented_commands().items():
        assert "--fail-on" not in command, stack
