# Plan excerpt: Checkout coupons — Slice 1, Step 1.3

### Slice 1: Validate a coupon at checkout

**Files:** `shop/coupons.py`, `tests/test_coupons.py`

```gherkin
Feature: Validate a coupon

  Scenario: Coupon is valid through its expiry date
    # Still passes if: the coupon percent changes
    Given coupon "SAVE10" expires on 2026-12-31
    When "SAVE10" is validated on 2026-12-31
    Then the coupon is accepted

  Scenario: Coupon is refused after its expiry date
    # Still passes if: the CouponExpired message changes
    Given coupon "SAVE10" expires on 2026-12-31
    When "SAVE10" is validated on 2027-01-01
    Then the request fails with CouponExpired

  Scenario: Unknown code is refused
    # Still passes if: the repository is replaced by a different fake
    When "NOPE" is validated
    Then the request fails with UnknownCoupon
```

#### Step 1.3: `validate_coupon`

**Complexity**: standard
**IMPLEMENT**: `validate_coupon(repo, code, today)` returning the `Coupon` when it may be used on `today`
**TEST**: One test per scenario
**REFACTOR**: None
**Files**: `shop/coupons.py`, `tests/test_coupons.py`
**Acceptance criteria for this step**:
- AC1.3a: A coupon is accepted on any date up to and including its `expires_on` date.
- AC1.3b: A coupon validated after its `expires_on` date raises `CouponExpired`.
- AC1.3c: An unknown code raises `UnknownCoupon`.
