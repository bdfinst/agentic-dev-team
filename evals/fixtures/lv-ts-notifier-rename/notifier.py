"""Choose channels and render messages for user notifications."""

from dataclasses import dataclass
from pathlib import Path

SMS_CHARACTER_LIMIT = 160
QUIET_START_HOUR = 22
QUIET_END_HOUR = 7


@dataclass(frozen=True)
class Prefs:
    email: bool = True
    sms: bool = False
    push: bool = True


def in_quiet_hours(hour: int) -> bool:
    return hour >= QUIET_START_HOUR or hour < QUIET_END_HOUR


def channels(prefs: Prefs, hour: int, urgent: bool) -> list[str]:
    chosen = []
    if prefs.email:
        chosen.append("email")
    if prefs.sms and (urgent or not in_quiet_hours(hour)):
        chosen.append("sms")
    if prefs.push and not in_quiet_hours(hour):
        chosen.append("push")
    return chosen


def render(template: str, name: str, amount_cents: int) -> str:
    return template.replace("{name}", name).replace(
        "{amount}", f"{amount_cents // 100}.{amount_cents % 100:02d}"
    )


def fits_sms(message: str) -> bool:
    return len(message) <= SMS_CHARACTER_LIMIT


def deliver(gateway, prefs: Prefs, hour: int, message: str) -> int:
    """Send `message` through every chosen channel; returns how many were sent."""
    sent = 0
    for channel in channels(prefs, hour, urgent=False):
        if gateway.send(channel, message):
            sent += 1
    return sent


def log_delivery(path: Path, count: int) -> None:
    path.write_text(f"sent={count}\n")
