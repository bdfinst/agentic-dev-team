# retry

Retry a flaky call with exponential backoff and jitter.

## API

- `RetryPolicy(attempts=3, base_delay=0.5, max_delay=30.0, retry_on=(OSError, TimeoutError))` describes how to retry.
- `backoff_delay(attempt, base_delay=0.5, max_delay=30.0)` returns the delay after a failed attempt.
- `jittered(delay, spread=0.2)` varies a delay randomly.
- `is_retryable(error, policy)` tells whether an exception triggers another attempt.
- `DEFAULT_POLICY` is the `RetryPolicy` that `call_with_retry` uses when none is given.
- `call_with_retry(func, policy=DEFAULT_POLICY, sleep=time.sleep)` calls `func` until it succeeds.
- `RetryError` is raised when every attempt fails.
- `retry_async(func, policy)` is the asyncio version of `call_with_retry`.

## Example

```python
from retry import RetryPolicy, call_with_retry

policy = RetryPolicy(attempts=5, base_delay=1.0)
data = call_with_retry(fetch_report, policy=policy)
```
