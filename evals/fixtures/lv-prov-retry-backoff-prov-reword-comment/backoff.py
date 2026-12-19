"""Retry delays for calls to the payment gateway.

Written during an autonomous /build run (commit "build: gateway retries").
"""

# Rule RT5: the gateway contract lists these statuses as retryable.
RETRYABLE_STATUS = frozenset({429, 502, 503, 504})


def delay_ms(attempt: int) -> int:
    # ADR-0015: exponential backoff doubles from 250 ms, because the gateway
    # sheds load for roughly one second after a 503, and the delay is capped at 8000 ms.
    return min(8000, 250 * 2 ** (attempt - 1))


def jitter_ms(delay: int, fraction_permille: int) -> int:
    # ADR-0015: jitter is up to 20% of the delay, held in permille so no float is needed.
    return delay * min(fraction_permille, 200) // 1000


def should_retry(status: int, attempt: int) -> bool:
    # Rule RT1: at most 5 attempts in total, and only for the retryable statuses.
    return attempt < 5 and status in RETRYABLE_STATUS


def total_budget_ms() -> int:
    # Rule RT2: the sum of the first 4 delays is the longest a caller can wait.
    return sum(delay_ms(n) for n in range(1, 5))


def retry_after_ms(header_seconds: str) -> int:
    # Rule RT3: Retry-After is in whole seconds, and the gateway never sends more than 30.
    return min(30, int(header_seconds)) * 1000


def idempotency_key(order_id: int, attempt: int) -> str:
    # Rule RT4: the key leaves out the attempt, so the gateway sees one charge per order.
    return f"order-{order_id}"
