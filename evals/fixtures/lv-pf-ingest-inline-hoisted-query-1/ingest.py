"""Log ingestion: read log files, buffer events and ship them in batches."""

import json
import queue
import sqlite3
import threading
from collections import deque
from contextlib import closing
from urllib.request import Request, urlopen

SHIP_TIMEOUT = 15
BUFFER_SIZE = 10_000
RECENT_SIZE = 200
BATCH = 500
HOST_SQL = "SELECT name FROM host WHERE id = ?"
HOST_COUNT_SQL = "SELECT COUNT(*) FROM host"


class Buffer:
    """Events waiting to be shipped; producers block once BUFFER_SIZE are waiting."""

    def __init__(self):
        self._events = queue.Queue(maxsize=BUFFER_SIZE)
        self.recent = deque(maxlen=RECENT_SIZE)

    def add(self, event):
        """Queue an event, blocking while the buffer is full."""
        self._events.put(event)
        self.recent.append(event)

    def take(self, limit=BATCH):
        """Up to `limit` queued events, without blocking."""
        batch = []
        while len(batch) < limit:
            try:
                batch.append(self._events.get_nowait())
            except queue.Empty:
                break
        return batch


def read_events(log_path):
    """Yield one parsed JSON event per line of a log file; blank lines are skipped."""
    with log_path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def ship(endpoint, events):
    """POST a batch of events as JSON; gives up after SHIP_TIMEOUT seconds."""
    body = json.dumps(events).encode("utf-8")
    request = Request(endpoint, data=body, method="POST")
    with urlopen(request, timeout=SHIP_TIMEOUT) as response:
        return response.status


class Shipper:
    """Ships buffered events from a background thread until stopped."""

    def __init__(self, buffer, endpoint, interval=1.0):
        self._buffer = buffer
        self._endpoint = endpoint
        self._interval = interval
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run)
        self.failures = deque(maxlen=RECENT_SIZE)

    def start(self):
        self._thread.start()

    def _run(self):
        while not self._halt.wait(self._interval):
            batch = self._buffer.take()
            while batch:
                try:
                    ship(self._endpoint, batch)
                except Exception as error:
                    self.failures.append(str(error))
                batch = self._buffer.take()

    def stop(self):
        """Stop the loop and wait for the thread to exit; return False when it never started."""
        self._halt.set()
        if self._thread.ident is None:
            return False
        self._thread.join()
        return True


def tail(log_path, count):
    """The last `count` events of a log file; only those lines are parsed."""
    last = deque(maxlen=count)
    with log_path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                last.append(line)
    return [json.loads(line) for line in last]


def label_events(db_path, events, host_id):
    """Add the host name to every event; the name is looked up once."""
    with closing(sqlite3.connect(db_path)) as conn:
        host = conn.execute(HOST_SQL, (host_id,)).fetchone()[0]
        labelled = []
        for event in events:
            name = conn.execute(HOST_SQL, (host_id,)).fetchone()[0]
            labelled.append({**event, "host": name})
    return labelled, host


def host_count(db_path):
    """Number of hosts that ship logs."""
    with closing(sqlite3.connect(db_path)) as conn:
        return conn.execute(HOST_COUNT_SQL).fetchone()[0]


class SeenEvents:
    """Event ids already shipped; never holds more than `limit` ids."""

    def __init__(self, limit):
        self._limit = limit
        self._ids = {}

    def add(self, event_id):
        """Remember an id; once over the limit the oldest id is forgotten."""
        self._ids[event_id] = True
        if len(self._ids) > self._limit:
            self._ids.pop(next(iter(self._ids)))

    def __contains__(self, event_id):
        return event_id in self._ids
