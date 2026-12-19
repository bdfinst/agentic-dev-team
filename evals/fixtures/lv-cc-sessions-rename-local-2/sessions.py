"""A session store shared by worker threads, with expiry and a reaper."""

import queue
import threading
import time


class SessionStore:
    """Maps session ids to user ids with an expiry time.

    All access to `_sessions` happens under `_lock`; the counters are guarded by
    `_stats_lock`, which is always taken after `_lock` when both are needed.
    """

    def __init__(self, ttl, clock=time.monotonic):
        self._ttl = ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self._sessions = {}
        self._stats = {"created": 0, "expired": 0}

    def create(self, session_id, user_id):
        """Store a session; return False when the id is already in use."""
        with self._lock:
            if session_id in self._sessions:
                return False
            self._sessions[session_id] = (user_id, self._clock() + self._ttl)
            with self._stats_lock:
                self._stats["created"] += 1
            return True

    def touch(self, session_id):
        """Extend a live session; return False for an unknown or expired id."""
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None or record[1] <= self._clock():
                return False
            self._sessions[session_id] = (record[0], self._clock() + self._ttl)
            return True

    def rename(self, old_id, new_id):
        """Move a session to a new id; return False for an unknown id or a taken new id."""
        with self._lock:
            if old_id not in self._sessions or new_id in self._sessions:
                return False
            self._sessions[new_id] = self._sessions.pop(old_id)
            return True

    def revoke_user(self, user_id):
        """Remove every session of a user and return how many were removed."""
        with self._lock:
            doomed = [sid for sid, (uid, _) in self._sessions.items() if uid == user_id]
            for sid in doomed:
                del self._sessions[sid]
            return len(doomed)

    def user_for(self, session_id):
        """User id of a live session, else None."""
        with self._lock:
            entry = self._sessions.get(session_id)
            if entry is None or entry[1] <= self._clock():
                return None
            return entry[0]

    def reap(self):
        """Remove expired sessions and return how many were removed."""
        now = self._clock()
        with self._lock:
            dead = [sid for sid, (_, end) in self._sessions.items() if end <= now]
            for sid in dead:
                del self._sessions[sid]
            with self._stats_lock:
                self._stats["expired"] += len(dead)
            return len(dead)

    def stats(self):
        """Counters plus the number of live sessions, read together."""
        with self._lock, self._stats_lock:
            return dict(self._stats, live=len(self._sessions))

    def clear(self):
        """Remove every session and return how many there were."""
        with self._lock, self._stats_lock:
            removed = len(self._sessions)
            self._sessions.clear()
            self._stats["expired"] += removed
            return removed


class Reaper:
    """Calls `store.reap()` every `interval` seconds on a background thread."""

    def __init__(self, store, interval):
        self._store = store
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self._interval):
            self._store.reap()

    def stop(self):
        """Stop the loop and wait until the thread has exited; return False when it never started."""
        self._stop.set()
        if self._thread.ident is None:
            return False
        self._thread.join()
        return True


def _create(store, pair, results):
    try:
        results.put(store.create(*pair))
    except Exception as error:
        results.put(error)


def create_many(store, pairs):
    """Create the sessions on separate threads; return how many were new.

    The first error a thread hit is raised once every thread is done.
    """
    results = queue.Queue()
    threads = [
        threading.Thread(target=_create, args=(store, pair, results)) for pair in pairs
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    outcomes = [results.get() for _ in pairs]
    for outcome in outcomes:
        if isinstance(outcome, Exception):
            raise outcome
    return sum(outcomes)
