FREE_SHIPPING_CENTS = 5000
FLAT_FEE_CENTS = 499
MAX_WEIGHT_KG = 20
DOMESTIC_DAYS = 3
INTERNATIONAL_DAYS = 7
EXPRESS_MULTIPLIER = 2
HOME_COUNTRY = "US"


class ShippingError(Exception):
    pass


def shipping_fee(subtotal_cents, weight_kg):
    if subtotal_cents <= 0:
        raise ShippingError("empty order")
    if weight_kg > MAX_WEIGHT_KG:
        raise ShippingError("too heavy")
    if subtotal_cents >= FREE_SHIPPING_CENTS:
        return 0
    return FLAT_FEE_CENTS


def estimate_days(country):
    """Estimate days."""
    if country == HOME_COUNTRY:
        return DOMESTIC_DAYS
    return INTERNATIONAL_DAYS


def express_fee(fee_cents):
    return fee_cents * EXPRESS_MULTIPLIER
