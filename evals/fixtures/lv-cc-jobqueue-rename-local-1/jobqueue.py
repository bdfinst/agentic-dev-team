"""A small worker pool that runs each job key at most once."""

import queue
import threading


class JobPool:
    """Runs submitted jobs on worker threads.

    `_lock` guards `_seen`, `_results`, `_cancelled`, `_started` and
    `_finished`. `_log_lock` guards `_log` and is always taken after `_lock`.
    """

    def __init__(self, workers):
        self._jobs = queue.Queue()
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._seen = set()
        self._results = {}
        self._cancelled = set()
        self._log = []
        self._started = False
        self._finished = 0
        self._threads = [threading.Thread(target=self._work) for _ in range(workers)]

    def start(self):
        """Start the workers once; calling it again does nothing."""
        with self._lock:
            if self._started:
                return
            self._started = True
        for thread in self._threads:
            thread.start()

    def submit(self, key, func):
        """Queue `func` under `key`; return False when the key was already submitted."""
        with self._lock:
            if key in self._seen:
                return False
            self._seen.add(key)
        self._jobs.put((key, func))
        return True

    def cancel(self, key):
        """Cancel a job that has no result yet; return whether it was cancelled."""
        with self._lock:
            if key in self._results:
                return False
            self._cancelled.add(key)
            return True

    def retry(self, key):
        """Forget a key and its result so it can be submitted again."""
        with self._lock:
            self._seen.discard(key)
            self._results.pop(key, None)

    def _work(self):
        while True:
            item = self._jobs.get()
            if item is None:
                self._jobs.task_done()
                return
            key, func = item
            with self._lock:
                was_cancelled = key in self._cancelled
            outcome = None if was_cancelled else func()
            with self._lock:
                self._results[key] = outcome
                self._finished += 1
            self._jobs.task_done()

    def result(self, key):
        """Outcome of a finished job, else None."""
        with self._lock:
            return self._results.get(key)

    def drain(self):
        """Block until every queued job has finished; return how many finished."""
        self._jobs.join()
        with self._lock:
            return self._finished

    def shutdown(self):
        """Let queued jobs finish, then stop and join the workers."""
        for _ in self._threads:
            self._jobs.put(None)
        for thread in self._threads:
            thread.join()

    def audit(self):
        """Finished keys followed by the log, read together."""
        with self._lock, self._log_lock:
            return sorted(self._results) + list(self._log)

    def clear_log(self):
        """Empty the log and return how many entries it held."""
        with self._lock, self._log_lock:
            dropped = len(self._log)
            self._log.clear()
            return dropped
