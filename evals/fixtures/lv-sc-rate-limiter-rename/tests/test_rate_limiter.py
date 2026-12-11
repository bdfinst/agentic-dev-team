import pytest
from src.rate_limiter import (
    MAX_CLIENT_ID_LENGTH,
    REQUESTS_PER_WINDOW,
    WINDOW_SECONDS,
    RateLimiter,
)


@pytest.fixture
def limiter():
    return RateLimiter()


def use_up_the_window(limiter, client_id="alice", now=0):
    for _ in range(REQUESTS_PER_WINDOW):
        limiter.check(client_id, now)


def test_the_first_request_of_a_window_succeeds(limiter):
    assert limiter.check("alice", 0) == (200, {})


def test_the_last_request_within_the_limit_succeeds(limiter):
    for _ in range(REQUESTS_PER_WINDOW - 1):
        limiter.check("alice", 0)
    assert limiter.check("alice", 0) == (200, {})


def test_the_request_after_the_limit_is_refused_with_429(limiter):
    use_up_the_window(limiter)
    status, _ = limiter.check("alice", 1)
    assert status == 429


def test_a_refused_response_reports_the_seconds_left_in_the_window(limiter):
    use_up_the_window(limiter, now=0)
    assert limiter.check("alice", 10) == (429, {"retry_after": WINDOW_SECONDS - 10})


def test_a_request_one_second_before_the_window_ends_is_still_refused(limiter):
    use_up_the_window(limiter)
    status, _ = limiter.check("alice", WINDOW_SECONDS - 1)
    assert status == 429


def test_a_request_exactly_one_window_later_starts_a_new_window(limiter):
    use_up_the_window(limiter)
    assert limiter.check("alice", WINDOW_SECONDS) == (200, {})


def test_clients_are_counted_separately(limiter):
    use_up_the_window(limiter, "alice")
    assert limiter.check("bob", 0) == (200, {})


def test_a_blank_client_id_is_rejected(limiter):
    with pytest.raises(ValueError, match="client id required"):
        limiter.check("", 0)


def test_a_client_id_over_the_maximum_length_is_rejected(limiter):
    with pytest.raises(ValueError, match="client id too long"):
        limiter.check("x" * (MAX_CLIENT_ID_LENGTH + 1), 0)


def test_a_client_id_of_exactly_the_maximum_length_is_accepted(limiter):
    assert limiter.check("x" * MAX_CLIENT_ID_LENGTH, 0) == (200, {})


def test_remaining_counts_down_with_each_request(limiter):
    for _ in range(3):
        limiter.check("alice", 0)
    assert limiter.remaining("alice", 0) == REQUESTS_PER_WINDOW - 3


def test_reset_lets_a_refused_client_start_over(limiter):
    use_up_the_window(limiter)
    limiter.reset("alice")
    assert limiter.check("alice", 1) == (200, {})
