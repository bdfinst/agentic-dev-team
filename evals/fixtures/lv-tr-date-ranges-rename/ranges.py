"""Closed date ranges: length, overlap and merging."""

from dataclasses import dataclass
from datetime import date, timedelta

WEEK_LENGTH_DAYS = 7


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise ValueError("range ends before it starts")

    def days(self):
        return (self.end - self.start).days + 1

    def contains(self, day):
        return self.start <= day <= self.end

    def overlaps(self, other):
        return self.start <= other.end and other.start <= self.end

    def weeks(self):
        return self.days() // WEEK_LENGTH_DAYS


def merge(ranges):
    if not ranges:
        raise ValueError("nothing to merge")
    ordered = sorted(ranges, key=lambda item: item.start)
    merged = [ordered[0]]
    for current in ordered[1:]:
        last = merged[-1]
        if current.start <= last.end + timedelta(days=1):
            merged[-1] = DateRange(last.start, max(last.end, current.end))
        else:
            merged.append(current)
    return merged
