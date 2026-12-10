"""Meeting-room scheduling on a whole-hour grid."""

OPEN_HOUR = 8
CLOSE_HOUR = 18
MAX_BOOKING_HOURS = 4


def is_valid_slot(start, end):
    """True when the slot fits the rules for a booking.

    It must lie inside opening hours (start at 8 or later, end at 18 or
    earlier), have positive length, and last at most 4 hours.
    """
    if start < OPEN_HOUR:
        return False
    if end > CLOSE_HOUR:
        return False
    if end <= start:
        return False
    return end - start <= MAX_BOOKING_HOURS


def overlaps(first, second):
    """True when two (start, end) slots share time.

    Slots that only touch, where one ends exactly as the other starts, do not
    overlap.
    """
    return first[0] < second[1] and second[0] < first[1]


def book(calendar, room, start, end):
    """Add the slot to the room's list and return it.

    Raises ValueError for an invalid slot and for a slot that overlaps one
    already booked in the room.
    """
    if not is_valid_slot(start, end):
        raise ValueError(f"invalid slot {start}-{end}")
    room_slots = calendar.setdefault(room, [])
    for existing in room_slots:
        if overlaps(existing, (start, end)):
            raise ValueError(f"{room} is busy {existing[0]}-{existing[1]}")
    room_slots.append((start, end))
    return (start, end)


def free_hours(calendar, room):
    """Whole hours still open in `room`: opening hours minus booked hours."""
    booked = 0
    for start, end in calendar.get(room, []):
        booked += end - start
    return (CLOSE_HOUR - OPEN_HOUR) - booked


def describe(room, slot):
    """Label such as 'A1 09:00-11:00'."""
    return f"{room} {slot[0]:02d}:00-{slot[1]:02d}:00"


def next_open_start(calendar, room, length):
    """Earliest start hour with `length` free hours in `room`, or None.

    A slot may end exactly at closing time.
    """
    hour = OPEN_HOUR
    while hour + length <= CLOSE_HOUR:
        candidate = (hour, hour + length)
        if not any(overlaps(candidate, slot) for slot in calendar.get(room, [])):
            return hour
        hour += 1
    return None
