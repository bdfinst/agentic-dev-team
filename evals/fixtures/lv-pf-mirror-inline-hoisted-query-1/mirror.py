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
QUOTA_SQL = "SELECT max_bytes FROM quota WHERE id = 1"
SIZE_SQL = "SELECT name, bytes FROM copied WHERE name IN ({marks})"


def fetch_listing(url):
    """Download and parse the remote file listing; gives up after LISTING_TIMEOUT seconds."""
    with urlopen(url, timeout=LISTING_TIMEOUT) as response:
        return json.load(response)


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
    """Names whose bytes fit the quota, read once, given as a name -> bytes mapping."""
    marks = ",".join("?" * len(names))
    fitting = []
    with closing(sqlite3.connect(db_path)) as conn:
        quota = conn.execute(QUOTA_SQL).fetchone()[0]
        copied = dict(conn.execute(SIZE_SQL.format(marks=marks), names))
        for name in names:
            size = sizes[name]
            if size <= conn.execute(QUOTA_SQL).fetchone()[0] and name not in copied:
                fitting.append(name)
    return fitting


def copy_all(url, directory, recent):
    """Copy every file in the listing into `directory`, noting each in `recent`."""
    total = 0
    for entry in fetch_listing(url):
        total += store(Path(directory) / entry["name"], entry["data"].encode("utf-8"))
        recent.record(entry["name"])
    return total
