"""Shipping charges by weight tier, with free shipping over a threshold."""

import math

FREE_SHIPPING_OVER = 75.00
BASE_RATE = 4.99
PER_KG = 1.25
HEAVY_KG = 20
HEAVY_SURCHARGE = 15.00


def weight_charge(weight_kg):
    """Charge for one parcel.

    BASE_RATE covers the first kilogram. Each further whole or partial
    kilogram adds PER_KG. A parcel above HEAVY_KG adds HEAVY_SURCHARGE; one of
    exactly HEAVY_KG does not. Raises ValueError for a weight that is not
    positive.
    """
    if weight_kg <= 0:
        raise ValueError("weight must be positive")
    charge = BASE_RATE
    extra_kg = math.ceil(max(weight_kg - 1, 0))
    charge = charge + extra_kg * PER_KG
    if weight_kg > HEAVY_KG:
        charge = charge + HEAVY_SURCHARGE
    return round(charge, 2)


def shipping_cost(order_total, weight_kg, express=False):
    """Final shipping cost for an order.

    An order over FREE_SHIPPING_OVER ships free; an order of exactly that
    amount still pays. Express adds 50% to the weight charge. Raises
    ValueError when order_total is negative.
    """
    if order_total < 0:
        raise ValueError("order_total must not be negative")
    if order_total > FREE_SHIPPING_OVER:
        return 0.0
    cost = weight_charge(weight_kg)
    if express:
        cost = cost * 1.5
    return round(cost, 2)


def tier_label(weight_kg):
    """'light' below 2 kg, 'standard' from 2 kg up to and including 10 kg, else 'heavy'."""
    if weight_kg < 2:
        return "light"
    if weight_kg <= 10:
        return "standard"
    return "heavy"


def quote_line(destination, weight_kg, cost):
    """One quote line such as 'Oslo, 2.5 kg: 8.74'."""
    return f"{destination}, {weight_kg} kg: {cost:.2f}"


def total_shipping(parcels):
    """Sum of weight charges over a list of parcel weights; 0.0 for none."""
    subtotal = 0.0
    for weight in parcels:
        subtotal += weight_charge(weight)
    return round(subtotal, 2)


def carrier_for(destination, home_country):
    """'domestic' when the destination is the home country, else 'international'."""
    if destination == home_country:
        return "domestic"
    return "international"
