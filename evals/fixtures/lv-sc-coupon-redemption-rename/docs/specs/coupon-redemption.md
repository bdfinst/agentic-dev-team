# Spec: Coupon redemption

## Acceptance criteria

1. A coupon is valid for 30 days after it is issued; after that it is refused with `CouponError("expired")`.
2. A coupon may be redeemed at most 100 times; the next attempt is refused with `CouponError("exhausted")`.
3. `issue_coupon(code, percent, issued_on)` refuses a discount above 50 percent with `CouponError("discount too high")`.
4. An order below 1000 cents is refused with `CouponError("order too small")`.
5. Redeeming a coupon on an order discounts the order by the coupon percentage, rounded down to whole cents, and counts the redemption.
6. `remaining_uses(coupon)` returns how many redemptions the coupon has left.

## Scenarios

```gherkin
Scenario: A coupon past its validity is refused
  Given a coupon issued 31 days ago
  When it is redeemed on an eligible order
  Then redemption is refused with "expired"

Scenario: The hundredth redemption is the last
  Given a coupon redeemed 99 times
  When it is redeemed twice more
  Then the first succeeds and the second is refused with "exhausted"
```

## Plan — files to change

- `src/coupon_redemption.py` — implement issuing, redeeming and remaining uses.
- `tests/test_coupon_redemption.py` — cover all six criteria and both scenarios.
