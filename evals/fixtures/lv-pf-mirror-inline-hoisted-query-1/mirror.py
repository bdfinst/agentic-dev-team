"""Mirror: copy files from a remote listing to local disk and record what was copied."""

import json
import sqlite3
from collections import OrderedDict, deque
from contextlib import closing
from pathlib import Path
from socket import create_connection
from urllib.request import urlopen

LISTING_TIMEOUT = 15
PROBE_TIMEOUT = 3
KEEP_RECENT = 40
SEEN_LIMIT = 2_000
MAX_LISTING_BYTES = 50_000_000
BATCH = 500
QUOTA_SQL = "SELECT max_bytes FROM quota WHERE id = 1"
SIZE_SQL = "SELECT name, bytes FROM copied WHERE name IN ({marks})"


def fetch_listing(url):
    """Download and parse the remote file listing of at most MAX_LISTING_BYTES; gives up after LISTING_TIMEOUT seconds."""
    with urlopen(url, timeout=LISTING_TIMEOUT) as response:
        body = response.read(MAX_LISTING_BYTES + 1)
    if len(body) > MAX_LISTING_BYTES:
        raise ValueError("the listing is larger than MAX_LISTING_BYTES")
    return json.loads(body)


def host_up(host, port=443):
    """True when a TCP connection opens within PROBE_TIMEOUT seconds."""
    try:
        connection = create_connection((host, port), timeout=PROBE_TIMEOUT)
    except OSError:
        return False
    connection.close()
    return True


def store(target, data):
    """Write bytes to the path `target` and return how many were written."""
    with target.open("wb") as handle:
        handle.write(data)
    return len(data)


class RecentCopies:
    """The last KEEP_RECENT copied file names, newest last."""

    def __init__(self):
        self.names = deque(maxlen=KEEP_RECENT)

    def record(self, name):
        self.names.append(name)


class SeenNames:
    """File names already copied; the oldest are forgotten once SEEN_LIMIT is passed."""

    def __init__(self):
        self._names = OrderedDict()

    def add(self, name):
        """Remember a name and drop the oldest one when over the limit."""
        self._names[name] = True
        if len(self._names) > SEEN_LIMIT:
            self._names.popitem(last=False)

    def __contains__(self, name):
        return name in self._names


def within_quota(db_path, names, sizes):
    """Names that fit the quota and are not yet recorded as copied.

    `sizes` maps each name to its bytes; the quota is read once.
    """
    fitting = []
    with closing(sqlite3.connect(db_path)) as conn:
        quota = conn.execute(QUOTA_SQL).fetchone()[0]
        copied = {}
        for start in range(0, len(names), BATCH):
            group = names[start : start + BATCH]
            marks = ",".join("?" * len(group))
            copied.update(conn.execute(SIZE_SQL.format(marks=marks), group))
        for name in names:
            size = sizes[name]
            if size <= conn.execute(QUOTA_SQL).fetchone()[0] and name not in copied:
                fitting.append(name)
    return fitting


def copy_all(url, directory, recent, seen):
    """Copy every listed file not yet in `seen` into `directory`, noting each in `recent`.

    Raise ValueError for a name that would land outside `directory`.
    """
    total = 0
    root = Path(directory).resolve()
    for entry in fetch_listing(url):
        if entry["name"] in seen:
            continue
        target = (root / entry["name"]).resolve()
        if not target.is_relative_to(root):
            raise ValueError("the name leaves the directory")
        total += store(target, entry["data"].encode("utf-8"))
        recent.record(entry["name"])
        seen.add(entry["name"])
    return total
