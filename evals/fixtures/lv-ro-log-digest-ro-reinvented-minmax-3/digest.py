"""Summarise an application log: parse lines, count levels, find noisy sources and slow requests."""

from collections import Counter
from dataclasses import dataclass

SLOW_MS = 800
NOISY_PER_SOURCE = 50
KNOWN_LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")


@dataclass(frozen=True)
class Entry:
    source: str
    level: str
    duration_ms: int
    message: str


def parse_entry(line: str) -> Entry:
    source, level, duration, message = line.split("|", 3)
    return Entry(source.strip(), level.strip().upper(), int(duration), message.strip())


def parse_log(text: str) -> list[Entry]:
    return [parse_entry(row) for row in text.splitlines() if row.strip()]


def is_slow(entry: Entry) -> bool:
    return entry.duration_ms >= SLOW_MS and entry.level != "DEBUG"


def is_failure(entry: Entry) -> bool:
    return entry.level == "ERROR" or entry.message.lower().startswith("failed")


def source_key(source: str) -> str:
    return source.strip().lower().replace("_", "-")


def failures(entries: list[Entry]) -> list[Entry]:
    return [e for e in entries if is_failure(e)]


def slow_entries(entries: list[Entry]) -> list[Entry]:
    return [entry for entry in entries if is_slow(entry)]


def total_duration_ms(entries: list[Entry]) -> int:
    return sum(entry.duration_ms for entry in entries)


def error_duration_ms(entries: list[Entry]) -> int:
    return sum(e.duration_ms for e in entries if e.level == "ERROR")


def slowest_ms(entries: list[Entry]) -> int:
    return max(entry.duration_ms for entry in entries)


def fastest_ms(entries: list[Entry]) -> int:
    return min(entry.duration_ms for entry in entries)


def longest_message(entries: list[Entry]) -> int:
    longest = len(entries[0].message)
    for entry in entries:
        if len(entry.message) > longest:
            longest = len(entry.message)
    return longest


def has_error(entries: list[Entry]) -> bool:
    return any(entry.level == "ERROR" for entry in entries)


def levels_known(entries: list[Entry]) -> bool:
    return all(entry.level in KNOWN_LEVELS for entry in entries)


def level_counts(entries: list[Entry]) -> Counter:
    return Counter(entry.level for entry in entries)


def noisy_sources(entries: list[Entry]) -> list[str]:
    per_source = Counter(source_key(entry.source) for entry in entries)
    return sorted(name for name, count in per_source.items() if count > NOISY_PER_SOURCE)


def failing_sources(entries: list[Entry]) -> list[str]:
    return sorted({source_key(e.source) for e in failures(entries)})


def slow_report(entries: list[Entry]) -> list[str]:
    return [
        f"{source_key(entry.source)} {entry.duration_ms}ms"
        for entry in slow_entries(entries)
    ]


def slow_failure_ms(entries: list[Entry]) -> int:
    total = 0
    for entry in entries:
        if not is_failure(entry):
            continue
        if not is_slow(entry):
            continue
        if not entry.source:
            continue
        total += entry.duration_ms
    return total


def digest(text: str) -> str:
    entries = parse_log(text)
    counts = level_counts(entries)
    lines = [f"{level}: {counts.get(level, 0)}" for level in KNOWN_LEVELS]
    lines.append(f"failures: {len(failures(entries))}")
    lines.append(f"slow: {len(slow_entries(entries))}")
    return "\n".join(lines)
