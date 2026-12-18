"""A metrics registry shared by request-handling threads."""

import queue
import threading


class Registry:
    """Counters and gauges updated from many threads.

    Every read-modify-write of the counters and gauges holds `_lock`, so
    concurrent increments are never lost. History is guarded by
    `_history_lock`, always taken after `_lock`.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._history_lock = threading.Lock()
        self._counters = {}
        self._gauges = {}
        self._seen_events = set()
        self._history = []

    def increment(self, name, amount=1):
        """Add `amount` to the counter `name` and return the new value."""
        with self._lock:
            current = self._counters.get(name, 0)
            self._counters[name] = current + amount
            return self._counters[name]

    def add_many(self, values):
        """Add each (name, amount) pair under one lock hold; return the total added."""
        with self._lock:
            added = 0
            for name, amount in values:
                self._counters[name] = self._counters.get(name, 0) + amount
                added += amount
            return added

    def record_event(self, event_id, name):
        """Count `name` once per `event_id`; a redelivered event is ignored.

        Returns True when the event was counted.
        """
        with self._lock:
            if event_id in self._seen_events:
                return False
            self._seen_events.add(event_id)
            self._counters[name] = self._counters.get(name, 0) + 1
            return True

    def reset(self, name):
        """Remove the counter and gauge `name`; return the counter's last value."""
        with self._lock:
            value = self._counters.pop(name, 0)
            self._gauges.pop(name, None)
            return value

    def set_gauge(self, name, value):
        """Replace the gauge `name`."""
        with self._lock:
            self._gauges[name] = value

    def rotate(self, window):
        """Move the current counters into history; the counters restart from zero."""
        with self._lock, self._history_lock:
            self._history.append((window, dict(self._counters)))
            self._counters = {}

    def export(self):
        """History and live counters as one report."""
        with self._lock, self._history_lock:
            return {"history": list(self._history), "live": dict(self._counters)}


def _worker(registry, name, requests):
    for _ in range(requests):
        registry.increment(name)


def count_requests(registry, handlers, requests):
    """Run `requests` increments per handler name, each on its own thread."""
    threads = [
        threading.Thread(target=_worker, args=(registry, name, requests))
        for name in handlers
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return registry.export()


def _probe(registry, name, probe, failures):
    try:
        registry.set_gauge(name, probe())
    except Exception as error:
        failures.put(error)


def sample_gauges(registry, probes):
    """Read every probe on its own thread and store each reading as a gauge.

    When a probe raises, the first error is raised after all the probes have finished.
    """
    failures = queue.SimpleQueue()
    readers = []
    for name, probe in probes.items():
        sampler = threading.Thread(target=_probe, args=(registry, name, probe, failures))
        sampler.start()
        readers.append(sampler)
    for sampler in readers:
        sampler.join()
    if not failures.empty():
        raise failures.get()
    return registry.export()


class Flusher:
    """Writes the registry to `sink` every `interval` seconds on a background thread."""

    def __init__(self, registry, sink, interval):
        self._registry = registry
        self._sink = sink
        self._interval = interval
        self._halt = threading.Event()
        self._error = None
        self._thread = threading.Thread(target=self._run)

    def start(self):
        self._thread.start()

    def _run(self):
        try:
            while not self._halt.wait(self._interval):
                self._sink(self._registry.export())
        except Exception as error:
            self._error = error

    def stop(self):
        """Stop the loop and wait until the thread has exited.

        Return False when the loop never started. Raise the error that ended the loop, when
        the sink raised one.
        """
        self._halt.set()
        if self._thread.ident is None:
            return False
        self._thread.join()
        if self._error is not None:
            raise self._error
        return True
