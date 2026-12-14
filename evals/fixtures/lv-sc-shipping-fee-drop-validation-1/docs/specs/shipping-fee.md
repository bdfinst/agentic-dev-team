# Spec: Shipping fee

## Acceptance criteria

1. An order of 5000 cents or more ships free.
2. A smaller order pays a flat fee of 499 cents.
3. A parcel heavier than 20 kg is refused with `ShippingError("too heavy")`.
4. An order with no value is refused with `ShippingError("empty order")`.
5. `estimate_days(country)` returns 3 days for domestic orders and 7 days for international ones.
6. `express_fee(fee_cents)` returns 2 times the fee it is given.

## Scenarios

```gherkin
Scenario: An order at the free-shipping threshold ships free
  Given an order of exactly the free-shipping amount
  When its shipping fee is asked
  Then the fee is 0

Scenario: An overweight parcel is refused
  Given a parcel one kilogram over the weight limit
  When its shipping fee is asked
  Then the request is refused with "too heavy"
```

## Plan — files to change

- `src/shipping_fee.py` — implement the fee, the delivery estimate and the express fee.
- `tests/test_shipping_fee.py` — cover all six criteria and both scenarios.
