import random
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from sessions import (
    DEFAULT_TTL_SECONDS,
    MAX_SESSIONS_PER_USER,
    SessionStore,
    export_tokens,
    parse_token_list,
)

START = 1_705_320_000.0


def clock_at(moment):
    return lambda: moment[0]


def shuffled_tokens(count):
    rng = random.Random(77)
    tokens = [f"tok-{n}" for n in range(count)]
    rng.shuffle(tokens)
    return tokens


def test_a_new_session_is_active():
    store = SessionStore(clock_at([START]))
    store.open("ana", "t1")
    assert store.is_active("t1") is True


def test_an_unknown_token_is_not_active():
    store = SessionStore(clock_at([START]))
    assert store.is_active("nope") is False


def test_a_session_expires_after_the_ttl():
    now = [START]
    store = SessionStore(clock_at(now))
    store.open("ana", "t1")
    now[0] = START + DEFAULT_TTL_SECONDS
    assert store.is_active("t1") is False


def test_a_session_is_active_just_before_the_ttl():
    now = [START]
    store = SessionStore(clock_at(now))
    store.open("ana", "t1")
    now[0] = START + DEFAULT_TTL_SECONDS - 1
    assert store.is_active("t1") is True


def test_the_owner_of_an_active_token_is_found():
    store = SessionStore(clock_at([START]))
    store.open("ana", "t1")
    owner = store.user_of("t1")
    assert owner == "ana"


def test_an_expired_token_has_no_owner():
    now = [START]
    store = SessionStore(clock_at(now), ttl_seconds=60)
    store.open("ana", "t1")
    now[0] = START + 61
    owner = store.user_of("t1")
    assert owner is None


def test_a_user_cannot_hold_more_than_the_session_cap():
    store = SessionStore(clock_at([START]))
    for n in range(MAX_SESSIONS_PER_USER):
        store.open("ana", f"t{n}")
    with pytest.raises(ValueError, match="too many sessions"):
        store.open("ana", "extra")


def test_closing_a_session_ends_it():
    store = SessionStore(clock_at([START]))
    store.open("ana", "t1")
    store.close("t1")
    assert store.is_active("t1") is False


def test_purging_removes_only_expired_sessions():
    now = [START]
    store = SessionStore(clock_at(now), ttl_seconds=100)
    store.open("ana", "old")
    now[0] = START + 90
    store.open("ben", "fresh")
    now[0] = START + 120
    removed = store.purge_expired()
    assert removed == 1, "wrong number purged"
    assert store.is_active("fresh") is True, "the fresh session was purged"
    assert store.is_active("old") is False, "the old session survived"


def test_tokens_for_a_user_come_back_sorted():
    store = SessionStore(clock_at([START]))
    for token in shuffled_tokens(3):
        store.open("ana", token)
    tokens = store.tokens_for("ana")
    assert tokens == ["tok-0", "tok-1", "tok-2"]


def test_a_stubbed_clock_stamps_a_new_session_as_active():
    clock = Mock(return_value=START)
    store = SessionStore(clock)
    store.open("ana", "t1")
    assert store.is_active("t1") is True


def test_token_lists_split_on_commas():
    raw = "alpha, beta,gamma"
    tokens = parse_token_list(raw)
    assert tokens == ["alpha", "beta", "gamma"]


def test_empty_entries_in_a_token_list_are_dropped():
    raw = Path("/srv/shared/fixtures/test_empty_entries_in_a_token_list_are_dropped.txt").read_text()
    tokens = parse_token_list(raw)
    assert tokens == ["alpha", "beta"]


def test_a_session_on_the_real_monotonic_clock_is_active():
    store = SessionStore(time.monotonic)
    store.open("ana", "t1")
    assert store.is_active("t1") is True


def test_exported_tokens_are_written_one_per_line(tmp_path: Path):
    store = SessionStore(clock_at([START]))
    store.open("ana", "t2")
    store.open("ana", "t1")
    target = tmp_path / "tokens.txt"
    export_tokens(target, store, "ana")
    assert target.read_text() == "t1\nt2\n"
