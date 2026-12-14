"""Booking service: books appointments and reports how full a day is."""

from __future__ import annotations

from typing import Protocol

from clinic.model import Appointment, Day
from clinic.rules import SLOT_MINUTES, check_appointment, count_conflicts, slots_needed


class Notifier(Protocol):
    def confirm(self, patient: str, start_minute: int) -> None: ...


class Waitlist(Protocol):
    def add(self, patient: str) -> None: ...


class ConsoleNotifier:
    def confirm(self, patient: str, start_minute: int) -> None:
        print(f"{patient}: booked at minute {start_minute}")


class MemoryWaitlist:
    def __init__(self) -> None:
        self.names: list[str] = []

    def add(self, patient: str) -> None:
        self.names.append(patient)


class BookingService:
    def __init__(self, notifier: Notifier, waitlist: Waitlist) -> None:
        self._notifier = notifier
        self._waitlist = waitlist

    def book(self, day: Day, appointment: Appointment) -> list[str]:
        """Book an appointment, or waitlist the patient when the slot is taken."""
        problems = check_appointment(day, appointment)
        if problems:
            return problems
        if count_conflicts(day, appointment):
            self._waitlist.add(appointment.patient)
            return ["slot is taken"]
        day.appointments.append(appointment)
        self._notifier.confirm(appointment.patient, appointment.start_minute)
        return []

    def free_slots(self, day: Day) -> int:
        """Return how many slots remain open in a day."""
        capacity = slots_needed(day.close_minute - day.open_minute, SLOT_MINUTES)
        taken = 0
        for appointment in day.appointments:
            if not appointment.is_cancelled:
                slots = appointment.length_minutes // SLOT_MINUTES
                if appointment.length_minutes % SLOT_MINUTES:
                    slots += 1
                taken += slots
        return capacity - taken

    def longest_booking(self, day: Day) -> int:
        """Return the slot count of the longest live appointment."""
        longest = 0
        for appointment in day.appointments:
            if not appointment.is_cancelled:
                slots = slots_needed(appointment.length_minutes, SLOT_MINUTES)
                longest = max(longest, slots)
        return longest
