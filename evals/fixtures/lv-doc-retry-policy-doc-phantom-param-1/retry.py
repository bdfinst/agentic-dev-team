"""Retry helpers: exponential backoff delays and a call wrapper."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

T = TypeVar("T")


class RetryError(Exception):
    """Raised when every attempt of a retried call has failed.

    Attributes:
        attempts (int): How many calls were made.
        last_error (Exception): The exception from the final attempt.
    """

    def __init__(self, attempts: int, last_error: Exception) -> None:
        super().__init__(f"gave up after {attempts} attempts: {last_error}")
        self.attempts = attempts
        self.last_error = last_error


@dataclass(frozen=True)
class RetryPolicy:
    """How a call is retried.

    Attributes:
        attempts (int): Total calls to make, including the first.
        base_delay (float): Delay before the second call, in seconds.
        max_delay (float): Upper bound for any delay, in seconds.
        retry_on (tuple): Exception types that trigger another attempt.
    """

    attempts: int = 3
    base_delay: float = 0.5
    max_delay: float = 30.0
    retry_on: tuple[type[Exception], ...] = (OSError, TimeoutError)


DEFAULT_POLICY = RetryPolicy()


def backoff_delay(
    attempt: int, base_delay: float = 0.5, max_delay: float = 30.0
) -> float:
    """Compute the exponential delay that follows a failed attempt.

    Args:
        attempt (int): The attempt that just failed, counting from 1.
        base_delay (float): Delay after the first failure, in seconds. Defaults to 0.5.
        max_delay (float): Longest delay allowed, in seconds. Defaults to 30.0.

    Returns:
        float: base_delay doubled for each earlier failure, capped at max_delay.

    Raises:
        ValueError: If attempt is less than 1.
    """
    if attempt < 1:
        raise ValueError("attempt counts from 1")
    return min(base_delay * 2 ** (attempt - 1), max_delay)


def jittered(delay: float, spread: float = 0.2) -> float:
    """Spread a delay randomly so that many clients do not retry together.

    Args:
        delay (float): The delay to adjust, in seconds.
        spread (float): Fraction of the delay to vary by, from 0 to 1. Defaults to 0.2.

    Returns:
        float: A value between delay minus the spread and delay plus the spread.
    """
    return delay * (1 + random.uniform(-spread, spread))


def is_retryable(error: Exception, policy: RetryPolicy) -> bool:
    """Tell whether an exception should trigger another attempt.

    Args:
        error (Exception): The exception that was raised.
        policy (RetryPolicy): The policy that lists retryable types.

    Returns:
        bool: True if the error is an instance of one of the policy's types.
    """
    return isinstance(error, policy.retry_on)


def call_with_retry(
    func: Callable[[], T],
    policy: RetryPolicy = DEFAULT_POLICY,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Call func until it succeeds or the policy runs out of attempts.

    Args:
        func (Callable): A function that takes no arguments.
        policy (RetryPolicy): How many attempts to make and when to stop.
        sleep (Callable): Called with each delay in seconds. Defaults to time.sleep.
        on_retry (Callable): Called after each failed attempt. Defaults to None.

    Returns:
        The value returned by the first successful call.

    Raises:
        RetryError: If every attempt fails with a retryable error.
        Exception: Any error the policy does not list, raised immediately.
    """
    last_error: Exception | None = None
    for attempt in range(1, policy.attempts + 1):
        try:
            return func()
        except Exception as error:
            if not is_retryable(error, policy):
                raise
            last_error = error
            # no pause after the final attempt
            if attempt < policy.attempts:
                sleep(
                    jittered(
                        backoff_delay(attempt, policy.base_delay, policy.max_delay)
                    )
                )
    raise RetryError(policy.attempts, last_error)
