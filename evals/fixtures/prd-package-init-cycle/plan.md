# Plan: Cheapest carrier suggestion at checkout

**Created**: 2026-11-21
**Branch**: feat/cheapest-carrier
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Checkout lists carriers in a fixed order, so customers with light parcels often
pick the dearer one: 19% of orders under 2 kg chose the courier at about 3 EUR
more. Suggest the cheapest carrier that can take the parcel.

## Acceptance Criteria

- [ ] AC1: `Carrier.estimate(weight_kg)` returns the price in cents for that carrier, using the same rates as `quote`.
- [ ] AC2: `cheapest(weight_kg)` returns the code of the carrier with the lowest price among those whose `max_kg` allows the parcel.
- [ ] AC3: `cheapest` raises `ParcelTooHeavy` when no carrier allows the parcel.
- [ ] AC4: When two carriers tie on price, `cheapest` returns the one whose code sorts first.

## Slices

### Slice 1: Price estimate on a carrier

**Depends-on:** none
**Files:** `shipping/carriers.py`, `tests/shipping/test_estimate.py`

**Behavior:**

```gherkin
Feature: Carrier price estimate

  Scenario: Estimate matches the quote
    # Still passes if: the estimate is returned as a float number of euros
    Given carrier "post" and a parcel of 3 kg
    When the carrier estimates the parcel
    Then the price is 760 cents
```

**Steps:**

#### Step 1.1: `Carrier.estimate`

**Complexity**: standard
**IMPLEMENT**: Add `Carrier.estimate(weight_kg)` to `shipping/carriers.py`. It returns the carrier's price by calling `quote(self.code, weight_kg)` from the package's public API (`from shipping import quote`), so the estimate and the checkout quote can never drift apart
**TEST**: `post` at 3 kg gives 760; `courier` at 3 kg gives 1140; `post` at 21 kg raises `ParcelTooHeavy`
**REFACTOR**: None
**Files**: `shipping/carriers.py`, `tests/shipping/test_estimate.py`
**Covers**: AC1
**Commit**: `feat(shipping): add Carrier.estimate`

### Slice 2: Cheapest carrier

**Depends-on:** 1
**Files:** `shipping/cheapest.py`, `tests/shipping/test_cheapest.py`

**Behavior:**

```gherkin
Feature: Cheapest carrier

  Scenario: Light parcel goes to the cheaper carrier
    # Still passes if: carriers are iterated in reverse order
    Given a parcel of 2 kg
    When the cheapest carrier is chosen
    Then the answer is "post"

  Scenario: Parcel too heavy for the post
    # Still passes if: the error message wording changes
    Given a parcel of 30 kg
    When the cheapest carrier is chosen
    Then the answer is "courier"

  Scenario: No carrier can take it
    # Still passes if: the error names the heaviest allowed weight
    Given a parcel of 80 kg
    When the cheapest carrier is chosen
    Then the choice fails with "ParcelTooHeavy"

  Scenario: Equal prices
    # Still passes if: the tie is reported in the log
    Given two carriers that both price a 1 kg parcel at 500 cents
    When the cheapest carrier is chosen
    Then the carrier whose code sorts first is chosen
```

**Steps:**

#### Step 2.1: `cheapest`

**Complexity**: standard
**IMPLEMENT**: Add `cheapest(weight_kg)` to `shipping/cheapest.py`, filtering `CARRIERS` by `max_kg`, ordering by `(estimate, code)`, and raising `ParcelTooHeavy` when none remain
**TEST**: Parcels of 2, 30 and 80 kg give `post`, `courier` and `ParcelTooHeavy`; a tie fixture gives the lower code
**REFACTOR**: Extract the eligibility filter as `eligible(weight_kg)`
**Files**: `shipping/cheapest.py`, `tests/shipping/test_cheapest.py`
**Covers**: AC2, AC3, AC4
**Commit**: `feat(shipping): pick the cheapest carrier`

## Parallelization

```mermaid
graph TD
  S1[Slice 1] --> S2[Slice 2]
```

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |
| 2 | 2 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] `/code-review` passes

## Risks & Open Questions

- Checkout still lists carriers in the fixed order; showing the suggestion there is a separate plan.
