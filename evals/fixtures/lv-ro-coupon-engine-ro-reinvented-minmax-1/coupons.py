"""Coupon validation and discounting for a checkout: eligibility, stacking and price caps."""

from dataclasses import dataclass
from datetime import date

MAX_DISCOUNT_PERCENT = 50
MIN_BASKET_CENTS = 2000
MAX_COUPONS_PER_ORDER = 2
EMPLOYEE_EXTRA_PERCENT = 5


@dataclass(frozen=True)
class Coupon:
    code: str
    percent: int
    starts: date
    ends: date
    min_basket_cents: int = MIN_BASKET_CENTS
    stackable: bool = False


@dataclass(frozen=True)
class Line:
    sku: str
    price_cents: int
    quantity: int
    on_sale: bool = False


def is_live(coupon: Coupon, today: date) -> bool:
    return coupon.starts <= today <= coupon.ends


def meets_minimum(coupon: Coupon, basket_cents: int) -> bool:
    return basket_cents >= coupon.min_basket_cents


def can_stack(first: Coupon, second: Coupon) -> bool:
    return first.stackable and second.stackable and first.code != second.code


def code_key(code: str) -> str:
    return code.strip().upper()


def line_total_cents(line: Line) -> int:
    return line.price_cents * line.quantity


def basket_cents(lines: list[Line]) -> int:
    return sum(line_total_cents(line) for line in lines)


def full_price_cents(lines: list[Line]) -> int:
    return sum(line_total_cents(l) for l in lines if not l.on_sale)


def cheapest_unit_cents(lines: list[Line]) -> int:
    cheapest = lines[0].price_cents
    for line in lines:
        if line.price_cents < cheapest:
            cheapest = line.price_cents
    return cheapest


def priciest_unit_cents(lines: list[Line]) -> int:
    return max(line.price_cents for line in lines)


def largest_percent(coupons: list[Coupon]) -> int:
    return max(coupon.percent for coupon in coupons)


def any_stackable(coupons: list[Coupon]) -> bool:
    return any(coupon.stackable for coupon in coupons)


def all_live(coupons: list[Coupon], today: date) -> bool:
    return all(is_live(coupon, today) for coupon in coupons)


def discountable_cents(lines: list[Line]) -> int:
    total = 0
    for line in lines:
        if line.on_sale:
            continue
        if line.quantity <= 0:
            continue
        if line.price_cents <= 0:
            continue
        total += line_total_cents(line)
    return total


def usable(coupons: list[Coupon], lines: list[Line], today: date) -> list[Coupon]:
    total = basket_cents(lines)
    return [c for c in coupons if is_live(c, today) and meets_minimum(c, total)]


def apply_coupons(coupons: list[Coupon], lines: list[Line], today: date) -> int:
    chosen = usable(coupons, lines, today)[:MAX_COUPONS_PER_ORDER]
    if len(chosen) == 2 and not can_stack(chosen[0], chosen[1]):
        chosen = [max(chosen, key=lambda c: c.percent)]
    percent = min(sum(c.percent for c in chosen), MAX_DISCOUNT_PERCENT)
    return full_price_cents(lines) * percent // 100


def employee_percent(base_percent: int) -> int:
    return min(base_percent + EMPLOYEE_EXTRA_PERCENT, MAX_DISCOUNT_PERCENT)


def explain(coupon: Coupon, lines: list[Line], today: date) -> str:
    if not is_live(coupon, today):
        return f"{code_key(coupon.code)} is not valid today"
    if not meets_minimum(coupon, basket_cents(lines)):
        return f"{code_key(coupon.code)} needs a larger basket"
    return f"{code_key(coupon.code)} takes {coupon.percent}% off"


def lookup(coupons: list[Coupon], code: str) -> Coupon | None:
    wanted = code_key(code)
    for coupon in coupons:
        if code_key(coupon.code) == wanted:
            return coupon
    return None


def redeem_summary(coupon: Coupon, lines: list[Line], today: date) -> str:
    live = is_live(coupon, today)
    enough = meets_minimum(coupon, basket_cents(lines))
    return f"{coupon.code}: live={live} enough={enough}"
