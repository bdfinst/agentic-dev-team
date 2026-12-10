"""Scheduling rules: slot rounding, validation and day totals."""

from __future__ import annotations

from clinic.model import Appointment, Day

SLOT_MINUTES = 15


def slots_needed(minutes: int, slot_length: int) -> int:
    """Return how many whole slots cover a number of minutes."""
    slots = minutes // slot_length
    if minutes % slot_length:
        slots += 1
    return slots


def check_appointment(day: Day, appointment: Appointment) -> list[str]:
    """Return the reasons an appointment cannot be booked; empty when it can."""
    problems = []
    if appointment.start_minute < day.open_minute:
        problems.append("starts before opening")
    if appointment.start_minute + appointment.length_minutes > day.close_minute:
        problems.append("ends after closing")
    return problems


def booked_slots(day: Day) -> int:
    """Sum the slots taken by every live appointment in a day."""
    total = 0
    for appointment in day.appointments:
        if appointment.is_cancelled:
            continue
        if appointment.length_minutes <= 0:
            continue
        if appointment.start_minute < day.open_minute:
            continue
        slots = appointment.length_minutes // SLOT_MINUTES
        if appointment.length_minutes % SLOT_MINUTES:
            slots += 1
        total += slots
    return total


def count_conflicts(day: Day, appointment: Appointment) -> int:
    """Count the live appointments that overlap the proposed one."""
    conflicts = 0
    end_minute = appointment.start_minute + appointment.length_minutes
    for other in day.appointments:
        if other.is_cancelled:
            continue
        if other.start_minute >= end_minute:
            continue
        if other.start_minute + other.length_minutes > appointment.start_minute:
            conflicts += 1
    return conflicts
