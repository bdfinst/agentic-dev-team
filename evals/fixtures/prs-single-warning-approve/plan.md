# Plan: Show a delivery estimate on the cart page

**Created**: 2026-11-29
**Branch**: feat/cart-delivery-estimate
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Support answers about 900 "when will it arrive?" tickets a month, and 7% of
carts are abandoned at the shipping step after the customer fails to find a
delivery date. Show an estimated delivery date next to the shipping options on
the cart page, computed from the carrier's published transit days.

Alternative considered: calling each carrier's live quote API at the cart.
Rejected because two of the three carriers answer in over 3 seconds and the
published transit days are accurate to within a day for 94% of past orders.

## Acceptance Criteria

- [ ] AC1: Each shipping option on the cart page shows an estimated delivery date: the order date plus the carrier's transit days for the destination zone, skipping Sundays and carrier holidays.
- [ ] AC2: When the destination zone has no transit-days entry for a carrier, that option shows "Delivery date unavailable" and the option stays selectable.
- [ ] AC3: The estimate is shown only when the `delivery_estimate` flag is on; with the flag off, the cart page is unchanged.

## Slices

### Slice 1: Delivery estimate on the cart page

**Depends-on:** none
**Files:** `cart/delivery_estimate.py`, `cart/shipping_options.py`, `tests/cart/test_delivery_estimate.py`

**Behavior:**

```gherkin
Feature: Delivery estimate

  Scenario: Estimate skips Sundays
    # Still passes if: the date is shown in a different locale format
    Given the flag is on and carrier "post" has 2 transit days for zone "DE-1"
    And an order is placed on Friday 2026-12-04 for zone "DE-1"
    When the cart page shows the shipping options
    Then the "post" option shows an estimate of Tuesday 2026-12-08

  Scenario: Missing zone entry
    # Still passes if: the option order changes
    Given the flag is on and carrier "post" has no transit days for zone "XX-9"
    When the cart page shows the shipping options for zone "XX-9"
    Then the "post" option shows "Delivery date unavailable" and can be selected

  Scenario: Flag off
    # Still passes if: the page footer changes
    Given the flag is off
    When the cart page shows the shipping options
    Then no option shows an estimate
```

**Steps:**

#### Step 1.1: Estimate calculation

**Complexity**: standard
**IMPLEMENT**: Add `estimate(order_date, transit_days, holidays)` in `cart/delivery_estimate.py`, counting transit days over non-Sunday, non-holiday dates
**TEST**: Friday plus 2 days gives Tuesday; a holiday on Monday pushes it to Wednesday; 0 transit days gives the next shipping day
**REFACTOR**: Extract `next_shipping_day(date, holidays)`
**Files**: `cart/delivery_estimate.py`, `tests/cart/test_delivery_estimate.py`
**Covers**: AC1
**Commit**: `feat(cart): compute a delivery estimate`

#### Step 1.2: Show it behind the flag

**Complexity**: standard
**IMPLEMENT**: In `cart/shipping_options.py`, add the estimate to each option when the flag is on, or "Delivery date unavailable" when the zone has no entry
**TEST**: Option rendering with the flag on, with a missing zone, and with the flag off
**REFACTOR**: None
**Files**: `cart/shipping_options.py`, `tests/cart/test_delivery_estimate.py`
**Covers**: AC1, AC2, AC3
**Commit**: `feat(cart): show the delivery estimate behind a flag`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Rollout and rollback

Enable the flag for 10% of carts for one week, then all. Rollback is turning
the flag off; no schema or order data changes ship.

## Risks & Open Questions

- Carrier holiday calendars come from the existing `carrier_calendar` table, which the logistics team updates each December.
