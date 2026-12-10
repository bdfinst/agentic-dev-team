"""A fixed-window request limiter, keyed by client."""

LIMIT = 100
WINDOW_SECONDS = 60
BURST_LIMIT = 10
BURST_SECONDS = 10


class WindowCounter:
    """Counts requests per client inside windows of WINDOW_SECONDS seconds.

    A window starts at the client's first request. A request made exactly
    WINDOW_SECONDS after the start belongs to the next window.
    """

    def __init__(self):
        self._starts = {}
        self._counts = {}

    def hit(self, client, now):
        """Record a request at time `now`; return the count in its window."""
        start = self._starts.get(client)
        if start is None or now - start >= WINDOW_SECONDS:
            self._starts[client] = now
            self._counts[client] = 0
        self._counts[client] = self._counts[client] + 1
        return self._counts[client]

    def allowed(self, client, now):
        """True while the request is within LIMIT, counting this one.

        The 100th request in a window is allowed; the 101st is not.
        """
        return self.hit(client, now) <= LIMIT

    def remaining(self, client):
        """Requests left in the current window, never negative."""
        consumed = self._counts.get(client, 0)
        return max(LIMIT - consumed, 0)

    def reset(self, client):
        """Forget the client's window."""
        self._starts.pop(client, None)
        self._counts.pop(client, None)


def validate_limits(limit, window):
    """Raises ValueError when `limit` or `window` is not positive."""
    if limit <= 0:
        raise ValueError("limit must be positive")
    if window <= 0:
        raise ValueError("window must be positive")


def is_burst(timestamps, now):
    """True when BURST_LIMIT or more requests came in the last BURST_SECONDS.

    A request exactly BURST_SECONDS old still counts.
    """
    recent = [t for t in timestamps if now - t <= BURST_SECONDS]
    return len(recent) >= BURST_LIMIT


def should_block(count, strict):
    """True when `count` is over the limit.

    In strict mode the limit is BURST_LIMIT instead of LIMIT.
    """
    limit = BURST_LIMIT if strict else LIMIT
    return count > limit


def format_status(client, count):
    """Text such as 'alice: 12/100 requests'.

    A client over the limit gets ' (blocked)' appended.
    """
    text = f"{client}: {count}/{LIMIT} requests"
    if count > LIMIT:
        text = text + " (blocked)"
    return text
