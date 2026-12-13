"""Token buckets and a shared budget, used by request threads."""

import queue
import threading
import time


class TokenBucket:
    """Refills `rate` tokens per second up to `capacity`; safe to share between threads."""

    def __init__(self, rate, capacity, clock=time.monotonic):
        self._rate = rate
        self._capacity = capacity
        self._clock = clock
        self._lock = threading.Lock()
        self._tokens = capacity
        self._updated = clock()

    def _refill(self):
        now = self._clock()
        refilled = (now - self._updated) * self._rate
        self._tokens = min(self._capacity, self._tokens + refilled)
        self._updated = now

    def try_take(self, count=1):
        """Take `count` tokens if available; return whether they were taken."""
        with self._lock:
            self._refill()
            if self._tokens < count:
                return False
            self._tokens -= count
            return True

    def available(self):
        """Tokens available now."""
        with self._lock:
            self._refill()
            return self._tokens

    def reset(self):
        """Refill the bucket to capacity."""
        with self._lock:
            self._tokens = self._capacity
            self._updated = self._clock()


class BucketRegistry:
    """One bucket per key, created on first use."""

    def __init__(self, rate, capacity):
        self._rate = rate
        self._capacity = capacity
        self._lock = threading.Lock()
        self._buckets = {}
        self._created = 0

    def bucket(self, key):
        """The bucket for `key`, created when missing."""
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = TokenBucket(self._rate, self._capacity)
                self._buckets[key] = bucket
                self._created += 1
            return bucket

    def allow(self, key, count=1):
        """Take `count` tokens from the bucket of `key`."""
        return self.bucket(key).try_take(count)

    def created(self):
        """How many buckets exist."""
        with self._lock:
            return self._created


class Quota:
    """A shared budget; every spend is recorded in an audit trail under a second lock."""

    def __init__(self, budget):
        self._budget_lock = threading.Lock()
        self._audit_lock = threading.Lock()
        self._remaining = budget
        self._trail = []
        self._seen_refunds = set()

    def spend(self, who, amount):
        """Spend from the budget if enough remains; return whether it was spent."""
        with self._budget_lock, self._audit_lock:
            if amount > self._remaining:
                return False
            self._remaining -= amount
            self._trail.append((who, amount))
            return True

    def report(self):
        """Remaining budget and the number of spends, read together."""
        with self._budget_lock, self._audit_lock:
            return self._remaining, len(self._trail)

    def top_up(self, amount):
        """Add `amount` to the budget."""
        with self._budget_lock:
            self._remaining += amount

    def refund(self, refund_id, amount):
        """Return `amount` to the budget once per refund id; a repeated id is ignored."""
        with self._budget_lock:
            if refund_id in self._seen_refunds:
                return False
            self._seen_refunds.add(refund_id)
            self._remaining += amount
            return True


def _worker(registry, key, requests, results):
    try:
        granted = sum(1 for _ in range(requests) if registry.allow(key))
    except Exception as error:
        results.put((key, error))
        return
    results.put((key, granted))


def hammer(registry, keys, requests):
    """Send `requests` per distinct key from one thread per key; return the granted counts.

    The first error a thread hit is raised once every thread is done.
    """
    distinct = list(dict.fromkeys(keys))
    results = queue.Queue()
    threads = [
        threading.Thread(target=_worker, args=(registry, key, requests, results))
        for key in distinct
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    counts = dict(results.get() for _ in distinct)
    for granted in counts.values():
        if isinstance(granted, Exception):
            raise granted
    return counts
