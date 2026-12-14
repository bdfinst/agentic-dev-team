"""Layered settings: defaults, a JSON file and environment variables."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

TRUE_WORDS = {"1", "true", "yes", "on"}
FALSE_WORDS = {"0", "false", "no", "off"}


def parse_bool(text: str) -> bool:
    """Read a boolean from text such as "yes" or "0".

    Args:
        text (str): The text to read, ignoring case and surrounding spaces.

    Returns:
        bool: True for 1, true, yes or on; False for 0, false, no or off.

    Raises:
        ValueError: If the text is none of those words.
    """
    word = text.strip().lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise ValueError(f"not a boolean: {text!r}")


def merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Combine two settings mappings, with the second one winning.

    Args:
        base (dict): The lower-priority settings.
        override (dict): The higher-priority settings. Nested mappings merge key by key.

    Returns:
        dict: A new mapping. Neither input is changed.
    """
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def read_json(path: Path) -> dict[str, Any]:
    """Read a JSON settings file.

    Args:
        path (Path): The file to read.

    Returns:
        dict: The settings, or an empty dict when the file does not exist.

    Raises:
        TypeError: If the file holds JSON that is not an object.
    """
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError(f"{path} must hold a JSON object")
    return data


def from_env(prefix: str, environ: dict[str, str] | None = None) -> dict[str, str]:
    """Collect environment variables that start with a prefix.

    Args:
        prefix (str): The variable name prefix, such as "APP_".
        environ (dict | None): The variables to scan. Defaults to os.environ.

    Returns:
        dict: Lowercase names without the prefix mapped to their values.
    """
    source = os.environ if environ is None else environ
    return {
        name[len(prefix) :].lower(): value
        for name, value in source.items()
        if name.startswith(prefix)
    }


def get_int(settings: dict[str, Any], key: str, default: int | None = None) -> int:
    """Read an integer setting.

    Args:
        settings (dict): The settings to read from.
        key (str): The setting name.
        default (int | None): Returned when the key is missing. Defaults to None.
        minimum (int): Smallest accepted value. Defaults to None.

    Returns:
        int: The value converted with int().

    Raises:
        KeyError: If the key is missing and no default was given.
    """
    if key not in settings:
        if default is None:
            raise KeyError(key)
        return default
    return int(settings[key])


def load(path: Path, prefix: str = "APP_", **overrides: Any) -> dict[str, Any]:
    """Build the final settings from a file, the environment and explicit values.

    Args:
        path (Path): The JSON settings file. A missing file counts as empty.
        prefix (str): The environment variable prefix. Defaults to "APP_".
        **overrides: Settings that beat both the file and the environment.

    Returns:
        dict: The merged settings.
    """
    # the file has the lowest priority, then the environment, then overrides
    layers = [read_json(path), from_env(prefix), overrides]
    result: dict[str, Any] = {}
    for layer in layers:
        result = merge(result, layer)
    return result
