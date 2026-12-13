"""A token bucket that limits calls per client.

Written during an autonomous /build run (commit "build: rate limiter").
"""

BUCKET_CAPACITY = 20


class TokenBucket:
    def __init__(self, now_ms: int):
        self.tokens_milli = BUCKET_CAPACITY * 1000
        self.updated_ms = now_ms

    def refill(self, now_ms: int) -> None:
        # ADR-0018: tokens are held in thousandths, so a refill of 5 tokens per
        # second is exactly 5 milli-tokens per millisecond and no float is needed.
        elapsed = max(0, now_ms - self.updated_ms)
        self.tokens_milli = min(BUCKET_CAPACITY * 1000, self.tokens_milli + elapsed * 5)
        self.updated_ms = now_ms

    def allow(self, now_ms: int, cost: int = 1) -> bool:
        self.refill(now_ms)
        if self.tokens_milli >= cost * 1000:
            self.tokens_milli -= cost * 1000
            return True
        return False


def retry_after_ms(missing_milli: int) -> int:
    # Rule TB1: round the wait up to a whole millisecond, so a client never retries early.
    # The divisor is the ADR-0018 refill rate of 5 milli-tokens per millisecond.
    return -(-missing_milli // 5)


def bucket_key(client_id: str) -> str:
    # Rule TB2: keys are lower-cased and cut at 64 characters, the limit of the store.
    return client_id.lower()[:64]


def burst_allowance() -> int:
    # Rule TB3: a client may burst 20 calls, which is the full bucket.
    return BUCKET_CAPACITY


def penalty_cost(failed_logins: int) -> int:
    # Rule TB4: every failed login costs 3 tokens, so brute force drains the bucket fast.
    return 3 * failed_logins
