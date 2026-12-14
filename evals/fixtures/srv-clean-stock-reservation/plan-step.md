# Plan excerpt: Warehouse stock — Slice 2, Step 2.1

### Slice 2: Reserve stock for an order

**Files:** `warehouse/reservations.py`, `tests/test_reservations.py`

```gherkin
Feature: Reserve stock

  Scenario: Reservation reduces available stock
    # Still passes if: the Reservation gains an id field
    Given SKU "A-1" has 10 units available
    When 3 units of "A-1" are reserved
    Then the reservation is for 3 units
    And "A-1" has 7 units available

  Scenario: Reservation larger than stock is refused
    # Still passes if: the error message wording changes
    Given SKU "A-1" has 10 units available
    When 11 units of "A-1" are reserved
    Then the request fails with InsufficientStock
    And "A-1" still has 10 units available

  Scenario: Zero quantity is refused
    # Still passes if: negative quantities fail with a different message
    When 0 units of "A-1" are reserved
    Then the request fails with a ValueError
```

#### Step 2.1: `reserve`

**Complexity**: standard
**IMPLEMENT**: `reserve(inventory, sku, qty)` returning `Reservation(sku, qty)` and removing the units from the inventory
**TEST**: One test per scenario
**REFACTOR**: Name the lower bound `MIN_RESERVATION_QTY`
**Files**: `warehouse/reservations.py`, `tests/test_reservations.py`
**Acceptance criteria for this step**:
- AC2.1a: A reservation of `qty` units returns `Reservation(sku, qty)` and reduces the SKU's available units by `qty`.
- AC2.1b: A `qty` above the SKU's available units raises `InsufficientStock` and leaves the available units unchanged.
- AC2.1c: A `qty` below `MIN_RESERVATION_QTY` (1) raises `ValueError`.
