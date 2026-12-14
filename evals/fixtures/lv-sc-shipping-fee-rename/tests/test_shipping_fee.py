import pytest
from src.shipping_fee import (
    DOMESTIC_DAYS,
    STANDARD_FEE_CENTS,
    FREE_SHIPPING_CENTS,
    INTERNATIONAL_DAYS,
    MAX_WEIGHT_KG,
    ShippingError,
    estimate_days,
    express_fee,
    shipping_fee,
)


def test_an_order_at_the_free_shipping_amount_ships_free():
    assert shipping_fee(FREE_SHIPPING_CENTS, 1) == 0


def test_an_order_above_the_free_shipping_amount_ships_free():
    assert shipping_fee(FREE_SHIPPING_CENTS + 1, 1) == 0


def test_an_order_one_cent_below_the_free_shipping_amount_pays_the_flat_fee():
    assert shipping_fee(FREE_SHIPPING_CENTS - 1, 1) == STANDARD_FEE_CENTS


def test_a_parcel_of_exactly_the_maximum_weight_is_accepted():
    assert shipping_fee(1000, MAX_WEIGHT_KG) == STANDARD_FEE_CENTS


def test_a_parcel_over_the_maximum_weight_is_refused():
    with pytest.raises(ShippingError, match="too heavy"):
        shipping_fee(1000, MAX_WEIGHT_KG + 1)


def test_an_order_with_no_value_is_refused():
    with pytest.raises(ShippingError, match="empty order"):
        shipping_fee(0, 1)


def test_a_domestic_order_takes_the_domestic_number_of_days():
    assert estimate_days("US") == DOMESTIC_DAYS


def test_an_international_order_takes_the_international_number_of_days():
    assert estimate_days("DE") == INTERNATIONAL_DAYS


def test_the_express_fee_is_the_standard_fee_times_the_multiplier():
    assert express_fee(STANDARD_FEE_CENTS) == 998
