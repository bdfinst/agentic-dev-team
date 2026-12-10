# limiter

Two rate limiters that take an injectable clock, which keeps them easy to test.

## TokenBucket

`TokenBucket(capacity, refill_per_second, clock=time.monotonic)` refills at a steady rate and allows bursts up to `capacity`.

- `allow(cost=1.0)` takes tokens and returns whether it succeeded.
- `wait_time(cost=1.0)` returns the seconds until enough tokens exist.
- `available()` returns the tokens in the bucket.
- `reset()` fills the bucket.

## SlidingWindowLimiter

`SlidingWindowLimiter(limit, window_seconds, clock=time.monotonic)` allows at most `limit` events in any window.

- `allow()` records an event and returns whether it was allowed.
- `remaining()` returns how many more events fit in the window.

## Example

```python
from limiter import TokenBucket

bucket = TokenBucket(capacity=10, refill_per_second=2.0)
if bucket.try_acquire(cost=3):
    handle_request()
```
