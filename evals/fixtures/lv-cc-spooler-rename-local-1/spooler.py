"""Print spooler: jobs queue under one lock, counters live under another, and the two are always taken queue first."""

import threading


class Spooler:
    """Accepts each job id once and hands queued jobs to printer threads."""

    def __init__(self, capacity):
        self._queue_lock = threading.Lock()
        self._stats_lock = threading.Lock()
        self._capacity = capacity
        self._pending = []
        self._seen = set()
        self._printed = 0
        self._pages = 0

    def submit(self, job_id, pages):
        """Queue a job; return False for a repeated id or when the queue is full."""
        with self._queue_lock:
            if job_id in self._seen:
                return False
            if len(self._pending) >= self._capacity:
                return False
            self._seen.add(job_id)
            self._pending.append((job_id, pages))
            return True

    def next_job(self):
        """Take the oldest queued job, or None when the queue is empty."""
        with self._queue_lock:
            if not self._pending:
                return None
            return self._pending.pop(0)

    def cancel(self, job_id):
        """Remove a queued job; return whether it was still queued."""
        with self._queue_lock:
            queued_before = len(self._pending)
            self._pending = [job for job in self._pending if job[0] != job_id]
            return len(self._pending) < queued_before

    def pending_count(self):
        """Number of queued jobs."""
        with self._queue_lock:
            return len(self._pending)

    def record_printed(self, pages):
        """Count one finished job of `pages` pages."""
        with self._stats_lock:
            self._printed += 1
            self._pages += pages

    def snapshot(self):
        """Queued, printed and page counts read at one instant."""
        with self._queue_lock, self._stats_lock:
            return len(self._pending), self._printed, self._pages

    def rotate_stats(self):
        """Return the printed and page counts and start both from zero."""
        with self._queue_lock, self._stats_lock:
            counts = (self._printed, self._pages)
            self._printed = 0
            self._pages = 0
            return counts


def print_all(spooler, printer, workers):
    """Print every queued job with `workers` concurrent printers; return the ids in finishing order.

    A job whose printer raises is dropped, and the first error is raised once every
    printer is done.
    """
    finished = []
    failures = []
    finished_lock = threading.Lock()

    def work():
        while True:
            job = spooler.next_job()
            if job is None:
                return
            try:
                printer(job)
            except BaseException as error:
                with finished_lock:
                    failures.append(error)
                continue
            spooler.record_printed(job[1])
            with finished_lock:
                finished.append(job[0])

    threads = [threading.Thread(target=work) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    if failures:
        raise failures[0]
    return list(finished)


class Monitor:
    """Records the queue depth every `interval` seconds."""

    def __init__(self, spooler, interval):
        self._spooler = spooler
        self._interval = interval
        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._depths = []
        self._ticks = 0
        self._thread = threading.Thread(target=self._run)

    def start(self):
        self._thread.start()

    def _run(self):
        while not self._halt.wait(self._interval):
            depth = self._spooler.pending_count()
            with self._lock:
                self._depths.append(depth)
                self._ticks += 1

    def stop(self):
        """Stop the loop and wait for the thread to exit."""
        self._halt.set()
        if self._thread.ident is not None:
            self._thread.join()
