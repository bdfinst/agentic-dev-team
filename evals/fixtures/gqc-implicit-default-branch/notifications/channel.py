"""Pick the channel a notification goes out on."""
from __future__ import annotations

CHANNELS = ("email", "sms", "push")
DEFAULT_CHANNEL = "email"


class UnknownChannel(Exception):
    pass


def channel_for(preferences: dict[str, str], user_id: str) -> str:
    channel = preferences.get(user_id, DEFAULT_CHANNEL)
    if channel not in CHANNELS:
        raise UnknownChannel(channel)
    return channel
