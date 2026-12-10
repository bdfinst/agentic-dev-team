# Spec: Table booking API

## Acceptance criteria

1. A valid booking request returns status 201 and the stored booking with a generated id.
2. A request without a guest name returns status 400 with error "guest required".
3. A request for more than 8 guests returns status 400 with error "party too large".
4. A request for a slot that is already booked returns status 409 with error "slot taken".
5. `get_booking(store, booking_id)` returns status 200 and the booking, or status 404 with error "not found" for an unknown id.
6. `cancel_booking(store, booking_id)` returns status 204 and frees the slot, or status 404 with error "no such booking" for an unknown id.

## Scenarios

```gherkin
Scenario: A booking for a taken slot is refused
  Given a booking for the 19:00 slot
  When another guest asks for the 19:00 slot
  Then the response status is 409 with error "slot taken"

Scenario: A cancelled slot can be booked again
  Given a booking for the 19:00 slot that has been cancelled
  When another guest asks for the 19:00 slot
  Then the response status is 201
```

## Plan — files to change

- `src/booking_api.py` — implement create, get and cancel.
- `tests/test_booking_api.py` — cover all six criteria and both scenarios.
