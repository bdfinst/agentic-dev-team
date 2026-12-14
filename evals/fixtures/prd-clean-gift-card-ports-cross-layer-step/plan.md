# Plan: Gift card top-up

**Created**: 2026-11-19
**Branch**: feat/gift-card-top-up
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

A gift card can be spent but never refilled, so a customer whose card runs out
must buy a new one and lose the code printed on their loyalty wallet. Let
support add value to an existing card.

## Acceptance Criteria

- [ ] AC1: Topping up card C by A cents increases C's balance by exactly A.
- [ ] AC2: Topping up an unknown code raises `UnknownCard` and changes no balance.
- [ ] AC3: A non-positive amount raises `ValueError` and changes no balance.

## Slices

### Slice 1: Top up a card

**Depends-on:** none
**Files:** `giftcards/model.py`, `giftcards/services/redemption.py`, `tests/giftcards/test_top_up.py`

**Behavior:**

```gherkin
Feature: Gift card top-up

  Scenario: Top-up adds value
    # Still passes if: the top-up is not written to the audit log
    Given card "GC-100" has a balance of 500 cents
    When support tops up "GC-100" by 250 cents
    Then "GC-100" has a balance of 750 cents

  Scenario: Unknown card
    # Still passes if: the exception message omits the code
    Given no card "GC-404" exists
    When support tops up "GC-404" by 100 cents
    Then the top-up fails with "UnknownCard"

  Scenario: Non-positive amount
    # Still passes if: zero and negative amounts share one error message
    Given card "GC-100" has a balance of 500 cents
    When support tops up "GC-100" by 0 cents
    Then the top-up fails with "ValueError"
    And "GC-100" has a balance of 500 cents
```

**Steps:**

#### Step 1.1: `GiftCard.top_up`

**Complexity**: standard
**IMPLEMENT**: Add `GiftCard.top_up(amount_cents)` beside `redeem`, raising `ValueError` for `amount_cents <= 0`
**TEST**: Top up 250 onto 500 gives 750; top up 0 and -1 raise and leave the balance unchanged
**REFACTOR**: Share the positive-amount guard between `redeem` and `top_up`
**Files**: `giftcards/model.py`, `tests/giftcards/test_top_up.py`
**Covers**: AC1, AC3
**Commit**: `feat(giftcards): add GiftCard.top_up`

#### Step 1.2: `RedemptionService.top_up`

**Complexity**: standard
**IMPLEMENT**: Add `top_up(code, amount_cents)` to `RedemptionService`, building a `PgGiftCardRepository` from `giftcards/adapters/pg_card_repo.py` inside the method to get, mutate and save the card (`UnknownCard` when missing)
**TEST**: Run against a Postgres test database; assert the stored balance, and that an unknown code raises and stores nothing
**REFACTOR**: Extract `_open_repository()` that builds the repository
**Files**: `giftcards/services/redemption.py`, `tests/giftcards/test_top_up.py`
**Covers**: AC1, AC2
**Commit**: `feat(giftcards): top up a card through the service`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] `/code-review` passes

## Risks & Open Questions

- The support console action that calls `top_up` is a separate plan owned by the support-tools team.
