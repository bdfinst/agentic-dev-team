"""Parse `key=value` settings text, apply defaults and validate them."""

from pathlib import Path

DEFAULTS = {"retries": "3", "timeout": "30", "mode": "safe"}
RETRY_CEILING = 10
ALLOWED_MODES = ("safe", "fast")


def parse_settings(text: str) -> dict[str, str]:
    settings: dict[str, str] = {}
    for number, row in enumerate(text.splitlines(), start=1):
        row = row.split("#", 1)[0].strip()
        if not row:
            continue
        if "=" not in row:
            raise ValueError(f"line {number}: expected key=value")
        key, value = row.split("=", 1)
        settings[key.strip()] = value.strip()
    return settings


def with_defaults(settings: dict[str, str]) -> dict[str, str]:
    return {**DEFAULTS, **settings}


def validate(settings: dict[str, str]) -> None:
    retries = int(settings["retries"])
    if not 0 <= retries <= RETRY_CEILING:
        raise ValueError(f"retries must be between 0 and {RETRY_CEILING}")
    if settings["mode"] not in ALLOWED_MODES:
        raise ValueError("mode must be safe or fast")


def load(path: Path) -> dict[str, str]:
    settings = with_defaults(parse_settings(path.read_text()))
    validate(settings)
    return settings


def load_from(source) -> dict[str, str]:
    """Load settings from any object with a `read()` method."""
    settings = with_defaults(parse_settings(source.read()))
    validate(settings)
    return settings
