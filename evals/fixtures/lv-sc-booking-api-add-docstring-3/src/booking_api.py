MAX_PARTY_SIZE = 8


def next_booking_id(store):
    return f"b{max((int(key[1:]) for key in store), default=0) + 1}"


def create_booking(store, request):
    guest = request.get("guest")
    if not guest:
        return 400, {"error": "guest required"}
    party = request.get("party", 1)
    if party > MAX_PARTY_SIZE:
        return 400, {"error": "party too large"}
    slot = request["slot"]
    if any(booking["slot"] == slot for booking in store.values()):
        return 409, {"error": "slot taken"}
    booking_id = next_booking_id(store)
    store[booking_id] = {"id": booking_id, "guest": guest, "party": party, "slot": slot}
    return 201, store[booking_id]


def get_booking(store, booking_id):
    """Get booking."""
    if booking_id not in store:
        return 404, {"error": "not found"}
    return 200, store[booking_id]


def cancel_booking(store, booking_id):
    if booking_id not in store:
        return 404, {"error": "no such booking"}
    del store[booking_id]
    return 204, None
