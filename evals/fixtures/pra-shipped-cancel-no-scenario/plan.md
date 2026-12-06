# Plan: Customer self-service order cancellation

**Created**: 2026-11-18
**Branch**: feat/order-self-cancel
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Customers email support to cancel orders (310 requests last month, most of
them for orders that had not left the warehouse). Let a customer cancel their
own order from the order page while it can still be stopped.

## Acceptance Criteria

- [ ] AC1: A customer who cancels their own order in status `pending` gets HTTP 200, the order status becomes `cancelled`, and each reserved item's stock is released.
- [ ] AC2: A customer who cancels their own order in status `paid` gets HTTP 200, the order status becomes `cancelled`, and a refund for the full amount is queued.
- [ ] AC3: A customer who cancels their own order in status `shipped` gets HTTP 409 with error code `ORDER_SHIPPED`; the order stays `shipped` and no refund is queued.
- [ ] AC4: Cancelling an order that is already `cancelled` returns HTTP 200 and changes nothing: no second refund and no second stock release.
- [ ] AC5: A customer who cancels an order that belongs to another customer gets HTTP 404 and the order is unchanged.

## Slices

### Slice 1: Cancel endpoint

**Depends-on:** none
**Files:** `orders/cancel.py`, `orders/routes.py`, `tests/orders/test_cancel.py`

**Behavior:**

```gherkin
Feature: Customer order cancellation

  Scenario Outline: Cancelling an order
    # Still passes if: the confirmation email is sent twice
    Given customer "dana" owns an order in status "<status>"
    When "dana" cancels the order
    Then the response status is 200
    And the order status is "cancelled"
    And <side effect>

    Examples:
      | status  | side effect                                  |
      | pending | the reserved stock is released               |
      | paid    | a refund for the full amount is queued       |

  Scenario: Cancelling twice changes nothing more
    # Still passes if: the second response body repeats the order summary
    Given customer "dana" owns an order that is already "cancelled"
    When "dana" cancels the order again
    Then the response status is 200
    And no second refund is queued
    And no second stock release happens

  Scenario: Another customer's order
    # Still passes if: the 404 body wording changes
    Given customer "lee" owns an order in status "paid"
    When "dana" cancels that order
    Then the response status is 404
    And the order status is still "paid"
```

**Steps:**

#### Step 1.1: Cancellation rules

**Complexity**: standard
**IMPLEMENT**: Add `cancel_order(order, customer_id)` in `orders/cancel.py` applying the status rules for `pending`, `paid`, `shipped` and `cancelled`, and refusing another customer's order
**TEST**: One test per status: `pending` releases stock, `paid` queues one refund, `shipped` raises `OrderShipped` and queues nothing, `cancelled` does nothing; a foreign order raises `OrderNotFound`
**REFACTOR**: Replace the status if-chain with a table of status to handler
**Files**: `orders/cancel.py`, `tests/orders/test_cancel.py`
**Covers**: AC1, AC2, AC3, AC4, AC5
**Commit**: `feat(orders): add self-service order cancellation rules`

#### Step 1.2: Route and error mapping

**Complexity**: standard
**IMPLEMENT**: Add `POST /orders/<id>/cancel` in `orders/routes.py`; map `OrderShipped` to 409 `ORDER_SHIPPED` and `OrderNotFound` to 404
**TEST**: Route tests for a pending order (200), a shipped order (409 with `ORDER_SHIPPED`, status still `shipped`), and another customer's order (404)
**REFACTOR**: Reuse the shared error-to-status table
**Files**: `orders/routes.py`, `tests/orders/test_cancel.py`
**Covers**: AC1, AC3, AC5
**Commit**: `feat(orders): expose order cancellation`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] Linter passes
- [ ] `/code-review` passes

## Risks & Open Questions

- Refund queuing reuses the existing `refunds.enqueue` call; its retry behavior is unchanged.
