"""Reorder planning for a warehouse: when stock runs low, how much to order and from whom."""

from dataclasses import dataclass

SAFETY_DAYS = 7
MAX_ORDER_UNITS = 5000
SLOW_MOVER_PER_DAY = 0.2
CASE_SIZES = {"bolt": 100, "washer": 250, "nut": 100}


@dataclass(frozen=True)
class StockLine:
    sku: str
    on_hand: int
    on_order: int
    sold_per_day: float
    lead_days: int
    supplier: str


def normalize_sku(sku: str) -> str:
    return sku.strip().upper()


def available_units(line: StockLine) -> int:
    return line.on_hand + line.on_order


def reorder_point(line: StockLine) -> float:
    return line.sold_per_day * (line.lead_days + SAFETY_DAYS)


def needs_reorder(line: StockLine) -> bool:
    return available_units(line) < reorder_point(line) and line.sold_per_day > 0


def is_slow_mover(line: StockLine) -> bool:
    return line.sold_per_day < SLOW_MOVER_PER_DAY and line.on_hand > 0


def order_quantity(line: StockLine) -> int:
    wanted = int(reorder_point(line) * 2 - available_units(line))
    case = CASE_SIZES.get(line.sku.split("-")[0], 1)
    rounded = -(-wanted // case) * case
    return min(rounded, MAX_ORDER_UNITS)


def total_on_hand(lines: list[StockLine]) -> int:
    return sum(line.on_hand for line in lines)


def total_on_order(lines: list[StockLine]) -> int:
    return sum(line.on_order for line in lines)


def slowest_seller(lines: list[StockLine]) -> float:
    return min(line.sold_per_day for line in lines)


def fastest_seller(lines: list[StockLine]) -> float:
    fastest = lines[0].sold_per_day
    for line in lines:
        if line.sold_per_day > fastest:
            fastest = line.sold_per_day
    return fastest


def longest_lead_days(lines: list[StockLine]) -> int:
    return max(line.lead_days for line in lines)


def any_on_order(lines: list[StockLine]) -> bool:
    return any(line.on_order > 0 for line in lines)


def all_stocked(lines: list[StockLine]) -> bool:
    return all(line.on_hand > 0 for line in lines)


def low_lines(lines: list[StockLine]) -> list[StockLine]:
    return [ln for ln in lines if needs_reorder(ln)]


def slow_skus(lines: list[StockLine]) -> list[str]:
    return [normalize_sku(ln.sku) for ln in lines if is_slow_mover(ln)]


def purchase_orders(lines: list[StockLine]) -> dict[str, list[tuple[str, int]]]:
    orders: dict[str, list[tuple[str, int]]] = {}
    for line in low_lines(lines):
        orders.setdefault(line.supplier, []).append(
            (normalize_sku(line.sku), order_quantity(line))
        )
    return orders


def days_of_cover(line: StockLine) -> float:
    if line.sold_per_day == 0:
        return float("inf")
    return available_units(line) / line.sold_per_day


def urgent(lines: list[StockLine]) -> list[str]:
    return [
        normalize_sku(line.sku)
        for line in lines
        if needs_reorder(line) and days_of_cover(line) < line.lead_days
    ]


def report_row(line: StockLine) -> str:
    status = "reorder" if needs_reorder(line) else "ok"
    return f"{normalize_sku(line.sku):<12}{available_units(line):>6}  {status}"
