# Spec: Request rate limiter

## Acceptance criteria

1. Each client may make 100 requests per window; the next request in the same window is refused with status 429.
2. A request within the limit succeeds with status 200.
3. A request made 60 seconds or more after its window opened starts a new window that counts from zero.
4. A refused response carries `retry_after`, the seconds left in the window.
5. A blank client id is rejected with `ValueError("client id required")`.
6. A client id longer than 64 characters is rejected with `ValueError("client id too long")`.
7. `remaining(client_id, now)` returns how many requests the client has left in its current window.
8. `reset(client_id)` clears the client's window so its next request counts from zero.

## Scenarios

```gherkin
Scenario: The request after the limit is refused
  Given a client that has used up its window
  When the client makes another request
  Then the response status is 429 and carries retry_after

Scenario: A new window starts after the old one ends
  Given a client that has used up its window
  When the client makes a request once the window has ended
  Then the response status is 200
```

## Plan — files to change

- `src/rate_limiter.py` — implement the limiter.
- `tests/test_rate_limiter.py` — cover all eight criteria and both scenarios.
