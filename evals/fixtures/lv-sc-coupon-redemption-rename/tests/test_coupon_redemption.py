from datetime import date, timedelta

import pytest
from src.coupon_redemption import (
    MAX_PERCENT,
    MAX_REDEMPTIONS,
    MIN_ORDER_CENTS,
    VALIDITY_DAYS,
    Coupon,
    CouponError,
    issue_coupon,
    redeem,
    remaining_uses,
)

ISSUED = date(2025, 1, 1)
ORDER_CENTS = 2000


def coupon(**overrides):
    return Coupon(**{"code": "SAVE", "percent": 20, "issued_on": ISSUED, **overrides})


def test_redeeming_discounts_the_order_by_the_coupon_percentage():
    discount, _ = redeem(coupon(), ORDER_CENTS, ISSUED)
    assert discount == 400


def test_the_discount_is_rounded_down_to_whole_cents():
    discount, _ = redeem(coupon(), 1999, ISSUED)
    assert discount == 399


def test_redeeming_counts_the_redemption():
    _, used = redeem(coupon(), ORDER_CENTS, ISSUED)
    assert used.redemptions == 1


def test_a_coupon_is_still_valid_on_its_last_day():
    last_day = ISSUED + timedelta(days=VALIDITY_DAYS)
    discount, _ = redeem(coupon(), ORDER_CENTS, last_day)
    assert discount == 400


def test_a_coupon_the_day_after_its_last_day_is_expired():
    after = ISSUED + timedelta(days=VALIDITY_DAYS + 1)
    with pytest.raises(CouponError, match="expired"):
        redeem(coupon(), ORDER_CENTS, after)


def test_the_last_allowed_redemption_succeeds():
    _, used = redeem(coupon(redemptions=MAX_REDEMPTIONS - 1), ORDER_CENTS, ISSUED)
    assert used.redemptions == MAX_REDEMPTIONS


def test_the_hundredth_redemption_is_the_last():
    _, used = redeem(coupon(redemptions=MAX_REDEMPTIONS - 1), ORDER_CENTS, ISSUED)
    with pytest.raises(CouponError, match="exhausted"):
        redeem(used, ORDER_CENTS, ISSUED)


def test_a_redemption_past_the_maximum_is_refused():
    with pytest.raises(CouponError, match="exhausted"):
        redeem(coupon(redemptions=MAX_REDEMPTIONS), ORDER_CENTS, ISSUED)


def test_an_order_of_exactly_the_minimum_is_accepted():
    discount, _ = redeem(coupon(), MIN_ORDER_CENTS, ISSUED)
    assert discount == 200


def test_an_order_below_the_minimum_is_refused():
    with pytest.raises(CouponError, match="order too small"):
        redeem(coupon(), MIN_ORDER_CENTS - 1, ISSUED)


def test_a_coupon_at_the_maximum_percentage_can_be_issued():
    assert issue_coupon("BIG", MAX_PERCENT, ISSUED).percent == MAX_PERCENT


def test_a_coupon_above_the_maximum_percentage_cannot_be_issued():
    with pytest.raises(CouponError, match="discount too high"):
        issue_coupon("HUGE", MAX_PERCENT + 1, ISSUED)


def test_remaining_uses_counts_down_with_each_redemption():
    assert remaining_uses(coupon(redemptions=3)) == MAX_REDEMPTIONS - 3
