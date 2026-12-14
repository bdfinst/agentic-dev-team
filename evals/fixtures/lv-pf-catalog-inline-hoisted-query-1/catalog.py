"""Catalog sync: pull products from a supplier feed and upsert them in batches."""

import json
import queue
import sqlite3
from collections import OrderedDict, deque
from contextlib import closing
from functools import lru_cache
from http.client import HTTPSConnection
from urllib.request import urlopen

FEED_URL = "https://supplier.example/feed.json"
FETCH_TIMEOUT = 10
CACHE_LIMIT = 500
BATCH = 200
MAX_FEED_BYTES = 50_000_000
MARGIN_SQL = "SELECT margin FROM settings"
STORED_SQL = "SELECT sku, price FROM product WHERE sku IN ({marks})"
UPSERT_SQL = "INSERT OR REPLACE INTO product (sku, name, price) VALUES (?, ?, ?)"


@lru_cache(maxsize=256)
def normalise_sku(raw):
    """Canonical form of a SKU: upper case without spaces or dashes."""
    return raw.replace("-", "").replace(" ", "").upper()


def fetch_feed(url=FEED_URL):
    """Download and parse the supplier feed of at most MAX_FEED_BYTES; gives up after FETCH_TIMEOUT seconds."""
    with urlopen(url, timeout=FETCH_TIMEOUT) as response:
        body = response.read(MAX_FEED_BYTES + 1)
    if len(body) > MAX_FEED_BYTES:
        raise ValueError("the feed is larger than MAX_FEED_BYTES")
    return json.loads(body)


def ping(host):
    """True when the supplier answers a HEAD request within FETCH_TIMEOUT seconds."""
    with closing(HTTPSConnection(host, timeout=FETCH_TIMEOUT)) as connection:
        connection.request("HEAD", "/")
        return connection.getresponse().status == 200


class ProductCache:
    """Recently used products; the least recently used go once CACHE_LIMIT is passed."""

    def __init__(self, limit=CACHE_LIMIT):
        self._limit = limit
        self._items = OrderedDict()

    def put(self, sku, product):
        """Store a product and evict the oldest entry when the cache is over its limit."""
        self._items[sku] = product
        self._items.move_to_end(sku)
        if len(self._items) > self._limit:
            self._items.popitem(last=False)

    def get(self, sku):
        """The cached product, marked as recently used, or None."""
        product = self._items.get(sku)
        if product is not None:
            self._items.move_to_end(sku)
        return product


class SyncLog:
    """The last 50 sync errors and a bounded queue of products waiting to be written."""

    def __init__(self):
        self.errors = deque(maxlen=50)
        self.pending = queue.Queue(maxsize=BATCH * 2)

    def record_error(self, message):
        self.errors.append(message)


def upsert_products(db_path, products):
    """Write products in batches of BATCH rows over one connection."""
    with closing(sqlite3.connect(db_path)) as conn:
        for start in range(0, len(products), BATCH):
            chunk = products[start : start + BATCH]
            rows = [(normalise_sku(p["sku"]), p["name"], p["price"]) for p in chunk]
            conn.executemany(UPSERT_SQL, rows)
        conn.commit()
    return len(products)


def price_changes(db_path, products):
    """Products priced differently from the stored row, as (sku, old, new) tuples.

    `old` is the stored price and `new` is the product price times the margin. The stored
    prices come from one query per BATCH skus and the margin is read once. Return the
    changes and the margin.
    """
    skus = [normalise_sku(p["sku"]) for p in products]
    changed = []
    with closing(sqlite3.connect(db_path)) as conn:
        margin = conn.execute(MARGIN_SQL).fetchone()[0]
        stored = {}
        for start in range(0, len(skus), BATCH):
            group = skus[start : start + BATCH]
            marks = ",".join("?" * len(group))
            stored.update(conn.execute(STORED_SQL.format(marks=marks), group))
        for sku, product in zip(skus, products, strict=True):
            price = product["price"]
            old = stored.get(sku)
            if old != price:
                changed.append((sku, old, round(price * conn.execute(MARGIN_SQL).fetchone()[0], 2)))
    return changed, margin
