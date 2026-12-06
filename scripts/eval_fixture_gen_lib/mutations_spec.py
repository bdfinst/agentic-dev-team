"""Seed profiles and mutations for the spec and Gherkin reviewers.

Each profile names a clean seed fixture in `evals/fixtures` and, per mutation,
the edits that apply it. A profile locates what it edits by text the seed
contains, so a seed that drifts makes the mutation fail loudly rather than
produce a wrong label.
"""

from __future__ import annotations

from .core import (
    DropLines,
    MutationKind,
    RemoveBlock,
    RenameIdentifier,
    Replace,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)

register_mutation(MutationKind("remove-test", "criterion"))
register_mutation(MutationKind("delete-scenario", "branch"))
register_mutation(MutationKind("rename", "rename", indexed=False))

_PAGINATION_TEST = '@pytest.mark.parametrize("page,size"'
_PAGINATION_BLOCKED = (
    "another test still asserts this criterion, so removing one test leaves it covered"
)

register_seed(
    SeedProfile(
        stem="srv-clean-pagination",
        agent="spec-reviewer",
        targets={
            "remove-test": (
                Target("AC1.2a", blocked=_PAGINATION_BLOCKED),
                Target("AC1.2b", blocked=_PAGINATION_BLOCKED),
                Target(
                    "the test of AC1.2c (out-of-range arguments raise ValueError) removed",
                    edits=(
                        RemoveBlock(
                            "tests/test_history_pagination.py", _PAGINATION_TEST
                        ),
                        RemoveBlock("diff.patch", _PAGINATION_TEST, prefix="+"),
                        DropLines("evidence.md", "test_out_of_range_arguments_raise"),
                        Replace("evidence.md", "FF.FFF", "FF."),
                        Replace(
                            "evidence.md", "5 failed, 1 passed", "2 failed, 1 passed"
                        ),
                        Replace("evidence.md", "......\n6 passed", "...\n3 passed"),
                        Replace("evidence.md", "211 passed", "208 passed"),
                    ),
                    finding_id="ac1-2c-out-of-range-untested",
                    keywords=(
                        "AC1.2c",
                        "ValueError",
                        "out-of-range",
                        "out of range",
                        "oversized",
                    ),
                ),
            ),
            "rename": (
                Target(
                    "the constant MAX_PAGE_SIZE renamed to PAGE_SIZE_LIMIT, behavior unchanged",
                    edits=(RenameIdentifier("MAX_PAGE_SIZE", "PAGE_SIZE_LIMIT"),),
                ),
            ),
        },
    )
)

_RESERVATION_TESTS = "tests/test_reservations.py"


def _remove_reservation_test(
    criterion: str,
    behavior: str,
    test: str,
    finding_id: str,
    keywords: tuple[str, ...],
    unused_import: tuple[Replace, ...] = (),
) -> Target:
    return Target(
        f"the test of {criterion} ({behavior}) removed",
        edits=(
            RemoveBlock(_RESERVATION_TESTS, f"def {test}("),
            *unused_import,
            RemoveBlock("diff.patch", f"def {test}(", prefix="+"),
            DropLines("evidence.md", f"::{test} "),
            Replace("evidence.md", "FFF\n", "FF\n"),
            Replace("evidence.md", "3 failed in", "2 failed in"),
            Replace("evidence.md", "...\n3 passed in", "..\n2 passed in"),
            Replace("evidence.md", "187 passed", "186 passed"),
        ),
        finding_id=finding_id,
        keywords=keywords,
    )


register_seed(
    SeedProfile(
        stem="srv-clean-stock-reservation",
        agent="spec-reviewer",
        targets={
            "remove-test": (
                _remove_reservation_test(
                    "AC2.1a",
                    "a reservation reduces available stock",
                    "test_reservation_reduces_available_stock",
                    "ac2-1a-stock-reduction-untested",
                    (
                        "AC2.1a",
                        "reduces available",
                        "reduce available",
                        "7 units",
                        "decrement",
                    ),
                ),
                _remove_reservation_test(
                    "AC2.1b",
                    "an oversized reservation raises InsufficientStock",
                    "test_reservation_larger_than_stock_is_refused",
                    "ac2-1b-oversized-reservation-untested",
                    (
                        "AC2.1b",
                        "InsufficientStock",
                        "larger than stock",
                        "more than available",
                        "exceeds available",
                    ),
                    # The removed test was the only user of the name; a formatter
                    # would strip it, so the generator does, keeping output stable.
                    unused_import=(
                        Replace(
                            _RESERVATION_TESTS,
                            "import InsufficientStock, reserve",
                            "import reserve",
                        ),
                        Replace(
                            "diff.patch",
                            "+from warehouse.reservations import InsufficientStock, reserve",
                            "+from warehouse.reservations import reserve",
                        ),
                    ),
                ),
                _remove_reservation_test(
                    "AC2.1c",
                    "a quantity below the minimum raises ValueError",
                    "test_zero_quantity_is_refused",
                    "ac2-1c-minimum-quantity-untested",
                    (
                        "AC2.1c",
                        "ValueError",
                        "zero quantity",
                        "quantity below",
                        "MIN_RESERVATION_QTY",
                    ),
                ),
            ),
            "rename": (
                Target(
                    "the constant MIN_RESERVATION_QTY renamed to MINIMUM_QUANTITY, behavior unchanged",
                    edits=(
                        RenameIdentifier("MIN_RESERVATION_QTY", "MINIMUM_QUANTITY"),
                    ),
                ),
            ),
        },
    )
)

_LOCKOUT_TESTS = "tests/lockout.test.ts"


def _remove_lockout_test(
    title: str, summary: str, finding_id: str, keywords: tuple[str, ...]
) -> Target:
    return Target(
        f"the test '{title}' removed, leaving {summary} untested",
        edits=(RemoveBlock(_LOCKOUT_TESTS, f'it("{title}"', style="braces"),),
        finding_id=finding_id,
        keywords=keywords,
    )


register_seed(
    SeedProfile(
        stem="spec-all-criteria-met",
        agent="spec-compliance-review",
        config_fallback={
            "grader": "finding_ids",
            "statusField": "status",
            "findingFields": ["issues"],
            "requiredFields": ["status", "issues"],
        },
        targets={
            "remove-test": (
                _remove_lockout_test(
                    "returns a session for the correct password",
                    "criterion 1",
                    "session-on-correct-password-untested",
                    (
                        "criterion 1",
                        "returns a session",
                        "return a session",
                        "session for the correct password",
                    ),
                ),
                _remove_lockout_test(
                    "locks the account on the fifth consecutive wrong password",
                    "criterion 2 and its scenario",
                    "fifth-failure-lock-untested",
                    (
                        "criterion 2",
                        "fifth",
                        "5 consecutive",
                        "five consecutive",
                        "locks the account",
                    ),
                ),
                _remove_lockout_test(
                    "refuses the correct password on a locked account",
                    "criterion 3 and its scenario",
                    "locked-account-refusal-untested",
                    (
                        "criterion 3",
                        "refuses login",
                        "refuses the correct password",
                        "locked account refuses",
                        "refusal",
                    ),
                ),
                _remove_lockout_test(
                    "resets the failed-login count after a successful login",
                    "criterion 4",
                    "failed-login-reset-untested",
                    (
                        "criterion 4",
                        "resets the failed",
                        "reset the failed",
                        "reset to zero",
                        "back to zero",
                    ),
                ),
            ),
            "rename": (
                Target(
                    "the constant MAX_FAILED_LOGINS renamed to LOCKOUT_THRESHOLD, behavior unchanged",
                    edits=(RenameIdentifier("MAX_FAILED_LOGINS", "LOCKOUT_THRESHOLD"),),
                ),
            ),
        },
    )
)

_SHIPPING_FEATURE = "features/shipping_fee.feature"


def _delete_shipping_scenario(
    heading: str, branch: str, finding_id: str, keywords: tuple[str, ...]
) -> Target:
    return Target(
        f"the scenario '{heading}' deleted, leaving the {branch} branch uncovered",
        edits=(RemoveBlock(_SHIPPING_FEATURE, heading),),
        finding_id=finding_id,
        keywords=keywords,
    )


register_seed(
    SeedProfile(
        stem="gqc-clean-shipping-fee",
        agent="gherkin-quality-critic",
        targets={
            "delete-scenario": (
                _delete_shipping_scenario(
                    "Scenario Outline: Flat rate below the free-shipping threshold",
                    "flat-rate",
                    "flat-rate-branch-uncovered",
                    (
                        "flat rate",
                        "flat-rate",
                        "below the threshold",
                        "below the free-shipping threshold",
                    ),
                ),
                _delete_shipping_scenario(
                    "Scenario: Free shipping at the threshold",
                    "free-shipping threshold",
                    "free-shipping-threshold-uncovered",
                    (
                        "free shipping at the threshold",
                        "at the threshold",
                        "at or above the threshold",
                        ">= FREE_SHIPPING_THRESHOLD",
                    ),
                ),
                _delete_shipping_scenario(
                    "Scenario: Negative subtotal is rejected",
                    "negative-subtotal",
                    "negative-subtotal-uncovered",
                    (
                        "negative subtotal",
                        "subtotal < 0",
                        "must not be negative",
                        "subtotal below zero",
                    ),
                ),
                _delete_shipping_scenario(
                    "Scenario: Unsupported country is rejected",
                    "unsupported-country",
                    "unsupported-country-uncovered",
                    (
                        "unsupported country",
                        "unsupported-country",
                        "UnsupportedCountry",
                        "not in RATES",
                    ),
                ),
            ),
            "rename": (
                Target(
                    "the constant RATES renamed to RATE_BY_COUNTRY, behavior unchanged",
                    edits=(RenameIdentifier("RATES", "RATE_BY_COUNTRY"),),
                ),
            ),
        },
    )
)

_REDEMPTION_FEATURE = "features/redemption.feature"


def _delete_redemption_scenario(
    heading: str, branch: str, finding_id: str, keywords: tuple[str, ...]
) -> Target:
    return Target(
        f"the scenario '{heading}' deleted, leaving the {branch} branch uncovered",
        edits=(RemoveBlock(_REDEMPTION_FEATURE, heading),),
        finding_id=finding_id,
        keywords=keywords,
    )


register_seed(
    SeedProfile(
        stem="gqc-clean-loyalty-redemption",
        agent="gherkin-quality-critic",
        targets={
            "delete-scenario": (
                _delete_redemption_scenario(
                    "Scenario: Discount is capped at the order total",
                    "order-total cap",
                    "discount-cap-uncovered",
                    (
                        "capped",
                        "cap at the order total",
                        "exceeds the order total",
                        "min(points",
                        "order total",
                    ),
                ),
                _delete_redemption_scenario(
                    "Scenario: Redemption below the minimum is rejected",
                    "below-minimum",
                    "below-minimum-redemption-uncovered",
                    (
                        "below the minimum",
                        "minimum redemption",
                        "MIN_REDEMPTION_POINTS",
                        "points < ",
                    ),
                ),
                _delete_redemption_scenario(
                    "Scenario: Redemption above the balance is rejected",
                    "above-balance",
                    "insufficient-points-uncovered",
                    (
                        "InsufficientPoints",
                        "insufficient points",
                        "more points than the balance",
                        "exceeds the balance",
                        "points > balance",
                    ),
                ),
            ),
            "rename": (
                Target(
                    "the constant MIN_REDEMPTION_POINTS renamed to MINIMUM_REDEMPTION, behavior unchanged",
                    edits=(
                        RenameIdentifier("MIN_REDEMPTION_POINTS", "MINIMUM_REDEMPTION"),
                    ),
                ),
            ),
        },
    )
)
