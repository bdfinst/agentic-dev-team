"""Appointment slots for a clinic: working hours, overlaps, free gaps and cancellations."""

from dataclasses import dataclass

DAY_START_MIN = 8 * 60
DAY_END_MIN = 18 * 60
SLOT_MIN = 30
BUFFER_MIN = 10
MAX_BOOKINGS_PER_DAY = 14


@dataclass(frozen=True)
class Booking:
    patient: str
    start_min: int
    length_min: int
    room: str
    cancelled: bool = False


def end_min(booking: Booking) -> int:
    return booking.start_min + booking.length_min + BUFFER_MIN


def overlaps(first: Booking, second: Booking) -> bool:
    return first.start_min < end_min(second) and second.start_min < end_min(first)


def within_hours(booking: Booking) -> bool:
    return booking.start_min >= DAY_START_MIN and end_min(booking) <= DAY_END_MIN


def is_active(booking: Booking) -> bool:
    return not booking.cancelled and booking.length_min > 0


def room_code(room: str) -> str:
    return room.strip().upper().replace(" ", "-")


def clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def active_bookings(bookings: list[Booking]) -> list[Booking]:
    return [b for b in bookings if is_active(b)]


def booked_minutes(bookings: list[Booking]) -> int:
    return sum(b.length_min for b in active_bookings(bookings))


def cancelled_minutes(bookings: list[Booking]) -> int:
    return sum(booking.length_min for booking in bookings if booking.cancelled)


def first_start(bookings: list[Booking]) -> int:
    earliest = bookings[0].start_min
    for b in bookings:
        if b.start_min < earliest:
            earliest = b.start_min
    return earliest


def last_end(bookings: list[Booking]) -> int:
    return max(end_min(b) for b in bookings)


def longest_booking_min(bookings: list[Booking]) -> int:
    return max(b.length_min for b in bookings)


def any_room_clash(bookings: list[Booking]) -> bool:
    return any(
        overlaps(a, b) and a.room == b.room
        for index, a in enumerate(bookings)
        for b in bookings[index + 1 :]
    )


def all_in_hours(bookings: list[Booking]) -> bool:
    return all(within_hours(b) for b in bookings)


def conflicts_with(candidate: Booking, bookings: list[Booking]) -> list[Booking]:
    return [other for other in active_bookings(bookings) if overlaps(candidate, other)]


def can_book(candidate: Booking, bookings: list[Booking]) -> bool:
    if len(active_bookings(bookings)) >= MAX_BOOKINGS_PER_DAY:
        return False
    return is_active(candidate) and within_hours(candidate) and not conflicts_with(candidate, bookings)


def free_gaps(bookings: list[Booking]) -> list[tuple[int, int]]:
    gaps = []
    cursor = DAY_START_MIN
    for booking in sorted(active_bookings(bookings), key=lambda b: b.start_min):
        if booking.start_min - cursor >= SLOT_MIN:
            gaps.append((cursor, booking.start_min))
        cursor = max(cursor, end_min(booking))
    if DAY_END_MIN - cursor >= SLOT_MIN:
        gaps.append((cursor, DAY_END_MIN))
    return gaps


def rooms_in_use(bookings: list[Booking]) -> list[str]:
    return sorted({room_code(b.room) for b in active_bookings(bookings)})


def agenda(bookings: list[Booking]) -> list[str]:
    ordered = sorted(active_bookings(bookings), key=lambda item: item.start_min)
    return [f"{clock(b.start_min)}-{clock(end_min(b))} {b.patient} ({room_code(b.room)})" for b in ordered]
