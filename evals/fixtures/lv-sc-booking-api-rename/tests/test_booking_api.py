import pytest
from src.booking_api import PARTY_SIZE_LIMIT, cancel_booking, create_booking, get_booking


@pytest.fixture
def store():
    return {}


def request(slot="19:00", guest="Ada", party=2):
    return {"slot": slot, "guest": guest, "party": party}


def test_a_valid_request_returns_201_and_the_stored_booking(store):
    status, booking = create_booking(store, request())
    assert (status, booking["id"], store[booking["id"]]) == (201, "b1", booking)


def test_each_booking_gets_its_own_generated_id(store):
    create_booking(store, request("19:00"))
    _, second = create_booking(store, request("20:00"))
    assert second["id"] == "b2"


def test_a_request_without_a_guest_name_is_refused_with_400(store):
    assert create_booking(store, request(guest="")) == (
        400,
        {"error": "guest required"},
    )


def test_a_party_of_exactly_the_maximum_size_is_accepted(store):
    status, _ = create_booking(store, request(party=PARTY_SIZE_LIMIT))
    assert status == 201


def test_a_party_above_the_maximum_size_is_refused_with_400(store):
    assert create_booking(store, request(party=PARTY_SIZE_LIMIT + 1)) == (
        400,
        {"error": "party too large"},
    )


def test_a_slot_that_is_already_booked_is_refused_with_409(store):
    create_booking(store, request("19:00"))
    assert create_booking(store, request("19:00", guest="Grace")) == (
        409,
        {"error": "slot taken"},
    )


def test_a_refused_request_stores_nothing(store):
    create_booking(store, request(party=PARTY_SIZE_LIMIT + 1))
    assert store == {}


def test_get_returns_200_and_the_booking(store):
    _, created = create_booking(store, request())
    assert get_booking(store, created["id"]) == (200, created)


def test_get_of_an_unknown_id_returns_404(store):
    assert get_booking(store, "b9") == (404, {"error": "not found"})


def test_cancel_returns_204_and_removes_the_booking(store):
    _, created = create_booking(store, request())
    assert (cancel_booking(store, created["id"]), store) == ((204, None), {})


def test_a_cancelled_slot_can_be_booked_again(store):
    _, created = create_booking(store, request("19:00"))
    cancel_booking(store, created["id"])
    status, _ = create_booking(store, request("19:00", guest="Grace"))
    assert status == 201


def test_cancel_of_an_unknown_id_returns_404(store):
    assert cancel_booking(store, "b9") == (404, {"error": "no such booking"})
