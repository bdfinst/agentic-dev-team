"""A small worker pool that runs each job key at most once."""

import queue
import threading


class JobPool:
    """Runs submitted jobs on worker threads.

    `_lock` guards `_seen`, `_results`, `_cancelled`, `_running`, `_started`,
    `_closed` and `_finished`. `_log_lock` guards `_log` and is always taken
    after `_lock`. A job that raises is finished like any other: its outcome is
    the exception, and `start` starts the threads under `_lock`.
    """

    def __init__(self, workers):
        self._jobs = queue.Queue()
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._seen = set()
        self._results = {}
        self._cancelled = set()
        self._running = set()
        self._log = []
        self._started = False
        self._closed = False
        self._finished = 0
        self._threads = [threading.Thread(target=self._work) for _ in range(workers)]

    def start(self):
        """Start the workers once; calling it again, or after shutdown, does nothing."""
        with self._lock:
            if self._started or self._closed:
                return
            self._started = True
            for thread in self._threads:
                thread.start()

    def submit(self, key, func):
        """Queue `func` under `key`; return False when the key was already submitted
        or the pool is shut down."""
        with self._lock:
            if self._closed or key in self._seen:
                return False
            self._seen.add(key)
            self._jobs.put((key, func))
        return True

    def cancel(self, key):
        """Cancel a queued job; return False when it is unknown, running or finished."""
        with self._lock:
            if key not in self._seen or key in self._results or key in self._running:
                return False
            self._cancelled.add(key)
            return True

    def forget(self, key):
        """Forget a finished key and its result so it can be submitted again.

        Return False while the job is still queued or running.
        """
        with self._lock:
            if key not in self._results:
                return False
            self._seen.discard(key)
            self._results.pop(key, None)
            self._cancelled.discard(key)
            return True

    def _work(self):
        while True:
            item = self._jobs.get()
            if item is None:
                self._jobs.task_done()
                return
            key, func = item
            with self._lock:
                was_cancelled = key in self._cancelled
                if not was_cancelled:
                    self._running.add(key)
            try:
                outcome = None if was_cancelled else func()
            except BaseException as error:
                outcome = error
            with self._lock, self._log_lock:
                self._running.discard(key)
                self._results[key] = outcome
                self._finished += 1
                self._log.append(key)
            self._jobs.task_done()

    def result(self, key):
        """Outcome of a finished job (the exception when it raised), else None."""
        with self._lock:
            return self._results.get(key)

    def drain(self):
        """Block until every queued job has finished; return how many finished.

        Raise RuntimeError when the pool was never started, since nothing would run the jobs.
        """
        with self._lock:
            if not self._started:
                raise RuntimeError("the pool was never started")
        self._jobs.join()
        with self._lock:
            return self._finished

    def shutdown(self):
        """Refuse new jobs, let queued jobs finish, then stop and join the workers.

        Jobs queued on a pool that was never started are dropped. A second call does nothing.
        """
        with self._lock:
            if self._closed:
                return
            self._closed = True
            started = self._started
        if not started:
            return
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
