"""Metrics rollup: aggregate samples into windows and keep a bounded history."""

import csv
import sqlite3
from collections import deque
from contextlib import closing
from functools import lru_cache
from urllib.request import Request, urlopen

SAMPLES_SQL = "SELECT ts, value FROM sample WHERE ts >= ? AND ts < ?"
SCALE_SQL = "SELECT scale FROM unit WHERE name = ?"
LATEST_SQL = "SELECT MAX(ts) FROM sample"
HISTORY_WINDOWS = 288
MAX_PENDING = 10_000
PUSH_TIMEOUT = 5


@lru_cache(maxsize=1024)
def bucket_start(timestamp, width):
    """Start of the window of `width` seconds that contains `timestamp`."""
    return timestamp - timestamp % width


def rollup(db_path, unit, start, end, step):
    """Sum the samples of each `step`-second window in [start, end), scaled to `unit`.

    A last window shorter than `step` is kept. Return the per-window values and the scale.

    All samples come from one query and the unit scale is read once.
    """
    windows = -(-(end - start) // step)
    with closing(sqlite3.connect(db_path)) as conn:
        scale = conn.execute(SCALE_SQL, (unit,)).fetchone()[0]
        totals = [0.0] * windows
        for ts, value in conn.execute(SAMPLES_SQL, (start, end)):
            scaled = value * conn.execute(SCALE_SQL, (unit,)).fetchone()[0]
            totals[(ts - start) // step] += scaled
    return totals, scale


def latest_timestamp(db_path):
    """Timestamp of the newest sample, or None for an empty table."""
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(LATEST_SQL).fetchone()[0]


def write_csv(csv_path, totals):
    """Write one `window,total` row per window; return the row count."""
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        for index, total in enumerate(totals):
            writer.writerow([index, total])
    return len(totals)


def push(url, body):
    """POST the rollup body to the dashboard; gives up after PUSH_TIMEOUT seconds."""
    request = Request(url, data=body, method="POST")
    with urlopen(request, timeout=PUSH_TIMEOUT) as response:
        return response.status


class Collector:
    """Keeps recent samples and the last HISTORY_WINDOWS rolled-up windows."""

    def __init__(self):
        self.windows = deque(maxlen=HISTORY_WINDOWS)
        self.alerts = deque(maxlen=HISTORY_WINDOWS)
        self._samples = deque()

    def add(self, sample):
        """Keep a sample; once over MAX_PENDING the oldest samples are dropped."""
        self._samples.append(sample)
        if len(self._samples) > MAX_PENDING:
            self._samples.popleft()

    def close_window(self, total):
        """Append a finished window to the history and return the number kept."""
        self.windows.append(total)
        return len(self.windows)
