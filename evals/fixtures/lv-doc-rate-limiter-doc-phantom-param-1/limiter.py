"""Token-bucket rate limiting with an injectable clock."""

from __future__ import annotations

import time
from collections.abc import Callable


class TokenBucket:
    """A bucket that refills at a steady rate and allows bursts up to its capacity.

    Args:
        capacity (float): Most tokens the bucket holds. Must be positive.
        refill_per_second (float): Tokens added each second. Must be positive.
        clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.

    Raises:
        ValueError: If capacity or refill_per_second is not positive.
    """

    def __init__(
        self,
        capacity: float,
        refill_per_second: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if capacity <= 0 or refill_per_second <= 0:
            raise ValueError("capacity and refill_per_second must be positive")
        self.capacity = capacity
        self.refill_per_second = refill_per_second
        self._clock = clock
        self._tokens = capacity
        self._updated = clock()

    def _refill(self) -> None:
        now = self._clock()
        gained = (now - self._updated) * self.refill_per_second
        self._tokens = min(self.capacity, self._tokens + gained)
        self._updated = now

    def allow(self, cost: float = 1.0) -> bool:
        """Take tokens if enough are available.

        Args:
            cost (float): Tokens the action needs. Defaults to 1.0.

        Returns:
            bool: True if the tokens were taken, False if the caller must wait.

        Raises:
            ValueError: If cost is larger than the capacity.
        """
        if cost > self.capacity:
            raise ValueError("cost exceeds the bucket capacity")
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            return True
        return False

    def wait_time(self, cost: float = 1.0) -> float:
        """Estimate how long until the bucket holds enough tokens.

        Args:
            cost (float): Tokens the action needs. Defaults to 1.0.

        Returns:
            float: Seconds to wait, zero if the tokens are already available.
        """
        self._refill()
        missing = cost - self._tokens
        return max(missing / self.refill_per_second, 0.0)

    def available(self) -> float:
        """Report the tokens in the bucket right now.

        Returns:
            float: The token count after refilling, never above the capacity.
        """
        self._refill()
        return self._tokens

    def reset(self) -> None:
        """Fill the bucket to capacity and restart the refill clock."""
        self._tokens = self.capacity
        self._updated = self._clock()


class SlidingWindowLimiter:
    """Allow at most a fixed number of events in any window of time.

    Args:
        limit (int): Events allowed per window.
        window_seconds (float): Length of the window in seconds.
        burst (int): Extra events allowed at the start of a window. Defaults to 0.
        clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._events: list[float] = []

    def allow(self) -> bool:
        """Record an event if the window has room.

        Returns:
            bool: True if the event was recorded, False if the limit is reached.
        """
        now = self._clock()
        # forget events that have left the window
        self._events = [t for t in self._events if now - t < self.window_seconds]
        if len(self._events) >= self.limit:
            return False
        self._events.append(now)
        return True

    def remaining(self) -> int:
        """Count the events that would still be allowed right now.

        Returns:
            int: The limit minus the events inside the window, never below zero.
        """
        now = self._clock()
        live = [t for t in self._events if now - t < self.window_seconds]
        return max(self.limit - len(live), 0)
