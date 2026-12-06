from datetime import date

import pytest
from shop.coupons import Coupon, CouponExpired, UnknownCoupon, validate_coupon
from tests.fakes import FakeCouponRepo

SAVE10 = Coupon(code="SAVE10", percent=10, expires_on=date(2026, 12, 31))


@pytest.fixture
def repo():
    return FakeCouponRepo([SAVE10])


def test_coupon_before_its_expiry_date_is_accepted(repo):
    assert validate_coupon(repo, "SAVE10", date(2026, 12, 30)) == SAVE10


def test_coupon_after_its_expiry_date_is_refused(repo):
    with pytest.raises(CouponExpired):
        validate_coupon(repo, "SAVE10", date(2027, 1, 1))


def test_unknown_code_is_refused(repo):
    with pytest.raises(UnknownCoupon):
        validate_coupon(repo, "NOPE", date(2026, 12, 30))
