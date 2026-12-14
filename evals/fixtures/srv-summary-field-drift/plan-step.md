# Plan excerpt: Order API — Slice 3, Step 3.1

### Slice 3: Order summary

**Files:** `shop/summary.py`, `tests/test_summary.py`, `tests/fakes.py`

```gherkin
Feature: Order summary

  Scenario: Summary counts items and totals in cents
    # Still passes if: the summary gains a currency field
    Given order "O-1" has 2 units at 450 cents and 1 unit at 350 cents
    When the summary of "O-1" is requested
    Then item_count is 3
    And total_cents is 1250

  Scenario: Unknown order is refused
    # Still passes if: the error message wording changes
    When the summary of "O-404" is requested
    Then the request fails with OrderNotFound
```

#### Step 3.1: `summarize_order`

**Complexity**: standard
**IMPLEMENT**: `summarize_order(repo, order_id)` returning a dict; a `FakeOrderRepo` in the test fakes
**TEST**: One test per scenario
**REFACTOR**: None
**Files**: `shop/summary.py`, `tests/test_summary.py`, `tests/fakes.py`
**Acceptance criteria for this step**:
- AC3.1a: `summarize_order` returns a dict with `item_count` (the sum of the line quantities) and `total_cents` (the sum of quantity times `unit_cents`, an integer number of cents).
- AC3.1b: An unknown order id raises `OrderNotFound`.
