"""Sales tax on invoice lines, in cents.

Written during an autonomous /build run (commit "build: invoice tax").
"""

from decimal import ROUND_HALF_EVEN, Decimal

# Rule TX0: the state rates are 8.25% standard and 3.5% reduced, held in basis points.
TAX_RATE_BASIS_POINTS = {"standard": 825, "reduced": 350, "exempt": 0}


def line_tax_cents(net_cents: int, category: str) -> int:
    rate = Decimal(TAX_RATE_BASIS_POINTS[category]) / Decimal(10000)
    # ADR-0021: half-even rounding on each line, because the tax office audits
    # per line and half-up drifts upward across a large invoice.
    return int((Decimal(net_cents) * rate).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def invoice_tax_cents(lines: list[tuple[int, str]]) -> int:
    # ADR-0021: tax is rounded per line and then summed, never rounded on the total.
    return sum(line_tax_cents(net, category) for net, category in lines)


def gross_cents(net_cents: int, category: str) -> int:
    return net_cents + line_tax_cents(net_cents, category)


def threshold_applies(net_cents: int) -> bool:
    # Rule TX1: the threshold flag is set from 5000 cents upward, so 5000 itself qualifies.
    return net_cents >= 5000


def rounding_unit() -> int:
    # Rule TX2: swiss-style cash rounding to 5 cents applies to the invoice total only.
    return 5


def tax_id_digits(tax_id: str) -> str:
    # Rule TX3: the tax id keeps its last 9 digits, whatever prefix the client typed.
    return "".join(ch for ch in tax_id if ch.isdigit())[-9:]
