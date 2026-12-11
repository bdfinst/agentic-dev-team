"""How the request evaluators write a parameter value into a URL.

OpenAPI writes a boolean as `true` and `false`, and a null as `null`. A value
in a path segment or a query string is percent-encoded, so `/`, `&`, and `=` in
a value never change the shape of the URL.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urlencode


def parameter_text(value: Any) -> str:
    """`value` as OpenAPI writes it: JSON for a boolean or null, else `str`."""
    return json.dumps(value) if isinstance(value, bool) or value is None else str(value)


def path_segment(value: Any) -> str:
    return quote(parameter_text(value), safe="")


def query_string(values: Mapping[str, Any]) -> str:
    return urlencode({name: parameter_text(value) for name, value in values.items()})
