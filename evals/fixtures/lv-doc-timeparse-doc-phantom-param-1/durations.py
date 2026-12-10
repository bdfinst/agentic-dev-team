"""Parse and format human-friendly durations such as "1h30m"."""

from __future__ import annotations

import re
from datetime import timedelta

UNITS = {"d": 86400, "h": 3600, "m": 60, "s": 1}
_PART = re.compile(r"(\d+)\s*([dhms])")


def parse_duration(text: str) -> int:
    """Convert a duration string into whole seconds.

    Args:
        text (str): Parts such as "2d", "1h30m" or "45s", with optional spaces.

    Returns:
        int: The total number of seconds.

    Raises:
        ValueError: If the text holds no part or has leftover characters.
    """
    remainder = text.strip().lower()
    total = 0
    matched = False
    for match in _PART.finditer(remainder):
        matched = True
        total += int(match.group(1)) * UNITS[match.group(2)]
    # anything the pattern did not consume makes the text invalid
    leftover = _PART.sub("", remainder).strip()
    if not matched or leftover:
        raise ValueError(f"not a duration: {text!r}")
    return total


def format_duration(seconds: int, short: bool = False) -> str:
    """Write seconds as days, hours, minutes and seconds.

    Args:
        seconds (int): A non-negative number of seconds.
        short (bool): Use unit letters instead of words. Defaults to False.

    Returns:
        str: For example "1 hour 30 minutes", or "1h30m" when short is true.

    Raises:
        ValueError: If seconds is negative.
    """
    if seconds < 0:
        raise ValueError("seconds must not be negative")
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    # largest unit first so the text reads left to right
    parts = [("d", "day", days), ("h", "hour", hours), ("m", "minute", minutes)]
    parts.append(("s", "second", secs))
    if short:
        text = "".join(f"{value}{letter}" for letter, _, value in parts if value)
        return text or "0s"
    words = [
        f"{value} {name}{'' if value == 1 else 's'}"
        for _, name, value in parts
        if value
    ]
    return " ".join(words) or "0 seconds"


def add_durations(*texts: str) -> int:
    """Add several duration strings together.

    Args:
        *texts (str): Duration strings accepted by parse_duration.
        separator (str): Text between the strings. Defaults to " ".

    Returns:
        int: The combined number of seconds.
    """
    return sum(parse_duration(text) for text in texts)


def to_timedelta(text: str) -> timedelta:
    """Convert a duration string into a timedelta.

    Args:
        text (str): A duration string accepted by parse_duration.

    Returns:
        timedelta: The same span of time.
    """
    return timedelta(seconds=parse_duration(text))


def clamp_duration(seconds: int, minimum: int = 0, maximum: int = 86400) -> int:
    """Limit a number of seconds to a range.

    Args:
        seconds (int): The value to limit.
        minimum (int): Smallest allowed value. Defaults to 0.
        maximum (int): Largest allowed value. Defaults to 86400, one day.

    Returns:
        int: The value, raised to minimum or lowered to maximum when needed.

    Raises:
        ValueError: If minimum is greater than maximum.
    """
    if minimum > maximum:
        raise ValueError("minimum is greater than maximum")
    return max(minimum, min(seconds, maximum))


def split_duration(seconds: int) -> tuple[int, int, int]:
    """Break seconds into hours, minutes and seconds.

    Args:
        seconds (int): A non-negative number of seconds.

    Returns:
        tuple[int, int, int]: Hours, minutes and seconds. Hours can exceed 23.
    """
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return hours, minutes, secs
