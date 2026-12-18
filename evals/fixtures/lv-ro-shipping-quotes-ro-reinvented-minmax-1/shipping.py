"""Shipping quotes for a small online shop: parcel sizing, surcharges and the free-shipping rule."""

from dataclasses import dataclass

FREE_SHIPPING_MIN_CENTS = 5000
OVERSIZE_CM = 120
HEAVY_GRAMS = 20_000
BASE_RATE_CENTS = 495
HEAVY_SURCHARGE_CENTS = 800
OVERSIZE_SURCHARGE_CENTS = 1200
ZONE_RATE_CENTS = {"local": 0, "national": 250, "international": 1500}


@dataclass(frozen=True)
class Parcel:
    length_cm: int
    width_cm: int
    height_cm: int
    weight_g: int
    fragile: bool = False


@dataclass(frozen=True)
class Order:
    subtotal_cents: int
    tier: str
    zone: str
    parcels: list[Parcel]


def qualifies_for_free_shipping(subtotal_cents: int, tier: str) -> bool:
    return subtotal_cents >= FREE_SHIPPING_MIN_CENTS and tier != "basic"


def is_oversize(parcel: Parcel) -> bool:
    return parcel.length_cm > OVERSIZE_CM or parcel.width_cm > OVERSIZE_CM


def is_heavy(parcel: Parcel) -> bool:
    return parcel.weight_g > HEAVY_GRAMS


def clean_zone(zone: str) -> str:
    return zone.strip().lower()


def parcel_surcharge(parcel: Parcel) -> int:
    surcharge = 0
    if is_heavy(parcel):
        surcharge += HEAVY_SURCHARGE_CENTS
    if is_oversize(parcel):
        surcharge += OVERSIZE_SURCHARGE_CENTS
    return surcharge


def zone_rate(zone: str) -> int:
    key = clean_zone(zone)
    if key not in ZONE_RATE_CENTS:
        raise ValueError(f"unknown shipping zone: {zone!r}")
    return ZONE_RATE_CENTS[key]


def total_weight_g(parcels: list[Parcel]) -> int:
    return sum(parcel.weight_g for parcel in parcels)


def heaviest_parcel_g(parcels: list[Parcel]) -> int:
    heaviest = parcels[0].weight_g
    for parcel in parcels:
        if parcel.weight_g > heaviest:
            heaviest = parcel.weight_g
    return heaviest


def lightest_parcel_g(parcels: list[Parcel]) -> int:
    return min(parcel.weight_g for parcel in parcels)


def any_fragile(parcels: list[Parcel]) -> bool:
    return any(parcel.fragile for parcel in parcels)


def surcharge_total(parcels: list[Parcel]) -> int:
    return sum(parcel_surcharge(parcel) for parcel in parcels)


def oversize_parcels(parcels: list[Parcel]) -> list[Parcel]:
    return [p for p in parcels if is_oversize(p)]


def heavy_parcels(parcels: list[Parcel]) -> list[Parcel]:
    return [p for p in parcels if is_heavy(p)]


def needs_freight(parcels: list[Parcel]) -> bool:
    return bool(oversize_parcels(parcels)) or len(heavy_parcels(parcels)) >= 3


def quote_cents(order: Order) -> int:
    if qualifies_for_free_shipping(order.subtotal_cents, order.tier):
        return 0
    rate = BASE_RATE_CENTS + zone_rate(order.zone)
    return rate + surcharge_total(order.parcels)


def free_shipping_gap_cents(subtotal_cents: int, tier: str) -> int:
    if qualifies_for_free_shipping(subtotal_cents, tier):
        return 0
    return FREE_SHIPPING_MIN_CENTS - subtotal_cents


def banner(basket_cents: int, plan: str) -> str:
    if qualifies_for_free_shipping(basket_cents, plan):
        return "Free shipping on this order"
    if plan == "basic":
        return "Upgrade your plan for free shipping"
    missing = free_shipping_gap_cents(basket_cents, plan) / 100
    return f"Add {missing:.2f} more for free shipping"


def checkout_flags(cart_total_cents: int, member_tier: str) -> dict[str, bool]:
    return {
        "free": qualifies_for_free_shipping(cart_total_cents, member_tier),
        "signature": cart_total_cents >= 20_000,
    }


def describe_zone(zone: str) -> str:
    return f"{clean_zone(zone)} rate {zone_rate(zone) / 100:.2f}"


def label_zone(raw_zone: str) -> str:
    return clean_zone(raw_zone).title()


def packing_summary(order: Order) -> str:
    parts = [f"{len(order.parcels)} parcel(s)", f"{total_weight_g(order.parcels)} g"]
    if any_fragile(order.parcels):
        parts.append("fragile")
    if needs_freight(order.parcels):
        parts.append("freight")
    return ", ".join(parts)
