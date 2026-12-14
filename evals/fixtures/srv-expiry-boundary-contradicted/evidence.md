# Verification evidence — Step 1.3

## RED (function body stubbed to `return None`)

```
$ pytest tests/test_coupons.py -q
FFF
FAILED tests/test_coupons.py::test_coupon_before_its_expiry_date_is_accepted - AssertionError: assert None == Coupon(code='SAVE10', percent=10, expires_on=datetime.date(2026, 12, 31))
FAILED tests/test_coupons.py::test_coupon_after_its_expiry_date_is_refused - Failed: DID NOT RAISE <class 'shop.coupons.CouponExpired'>
FAILED tests/test_coupons.py::test_unknown_code_is_refused - Failed: DID NOT RAISE <class 'shop.coupons.UnknownCoupon'>
3 failed in 0.10s
```

## GREEN

```
$ pytest tests/test_coupons.py -q
...
3 passed in 0.09s
```

## Suite

```
$ pytest -q
154 passed in 3.80s
```
