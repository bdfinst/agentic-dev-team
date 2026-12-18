"""Order pricing: line prices, tax and discounts from reference tables."""

import sqlite3
from collections import OrderedDict, deque
from contextlib import closing
from functools import lru_cache
from urllib.request import urlopen

TAX_SQL = "SELECT rate FROM tax WHERE region = ?"
DISCOUNT_SQL = "SELECT percent FROM discount WHERE code = ?"
PRICES_SQL = "SELECT sku, price FROM price WHERE sku IN ({marks})"
CURRENCY_SQL = "SELECT factor FROM currency WHERE code = ?"
RATE_URL = "https://rates.example/v1/{region}"
RATE_TIMEOUT = 4
RATE_MAX_BYTES = 64
CACHE_LIMIT = 256
HISTORY = 50
BATCH = 500


@lru_cache(maxsize=CACHE_LIMIT)
def cents(amount):
    """Whole cents in an amount given in currency units."""
    return round(amount * 100)


def fetch_rate(region):
    """Current tax rate for `region` from the rates service; gives up after RATE_TIMEOUT seconds.

    Raise ValueError when the reply is longer than RATE_MAX_BYTES.
    """
    with urlopen(RATE_URL.format(region=region), timeout=RATE_TIMEOUT) as reply:
        body = reply.read(RATE_MAX_BYTES + 1)
    if len(body) > RATE_MAX_BYTES:
        raise ValueError("the rate reply is longer than RATE_MAX_BYTES")
    return float(body)


class RateCache:
    """Tax rates by region; the oldest region leaves once CACHE_LIMIT is exceeded."""

    def __init__(self):
        self._rates = OrderedDict()
        self.history = deque(maxlen=HISTORY)

    def put(self, region, rate):
        """Keep a rate and evict the oldest one when the cache is over its limit."""
        self._rates[region] = rate
        self.history.append(region)
        if len(self._rates) > CACHE_LIMIT:
            self._rates.popitem(last=False)


def price_lines(db_path, region, lines):
    """Price (sku, quantity) lines including tax; return the lines and the tax rate.

    Prices come from one query per BATCH skus and the tax rate is read once.
    """
    skus = [sku for sku, _ in lines]
    with closing(sqlite3.connect(db_path)) as conn:
        tax = conn.execute(TAX_SQL, (region,)).fetchone()[0]
        prices = {}
        for start in range(0, len(skus), BATCH):
            group = skus[start : start + BATCH]
            marks = ",".join("?" * len(group))
            prices.update(conn.execute(PRICES_SQL.format(marks=marks), group))
        missing = [sku for sku in skus if sku not in prices]
        if missing:
            raise KeyError(missing[0])
        priced = []
        for sku, quantity in lines:
            unit = prices[sku]
            rate = 1 + tax
            priced.append((sku, round(unit * quantity * rate, 2)))
    return priced, tax


def apply_discount(db_path, code, amounts):
    """Take the percentage for `code` off every amount; return the amounts and the percentage."""
    with closing(sqlite3.connect(db_path)) as conn:
        percent = conn.execute(DISCOUNT_SQL, (code,)).fetchone()[0]
        reduced = []
        for amount in amounts:
            kept = 1 - percent / 100
            reduced.append(round(amount * kept, 2))
    return reduced, percent


def convert(db_path, currency, amounts):
    """Convert amounts with the factor for `currency`; return them and the factor."""
    with closing(sqlite3.connect(db_path)) as conn:
        factor = conn.execute(CURRENCY_SQL, (currency,)).fetchone()[0]
        converted = []
        for amount in amounts:
            scaled = amount * conn.execute(CURRENCY_SQL, (currency,)).fetchone()[0]
            converted.append(round(scaled, 2))
    return converted, factor


def order_total(db_path, region, code, lines):
    """Total of an order: priced lines, then the discount, in the order's region."""
    priced, tax = price_lines(db_path, region, lines)
    discounted, percent = apply_discount(db_path, code, [price for _, price in priced])
    return round(sum(discounted), 2), tax, percent
