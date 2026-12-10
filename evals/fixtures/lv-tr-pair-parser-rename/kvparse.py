"""Parse `key=value;key=value` strings into dictionaries."""

PAIR_COUNT_LIMIT = 50


def parse_pairs(text):
    if not text.strip():
        return {}
    pairs = {}
    for chunk in text.split(";"):
        if not chunk.strip():
            continue
        if "=" not in chunk:
            raise ValueError(f"missing '=' in pair: {chunk.strip()}")
        key, value = chunk.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError("pair has an empty key")
        if key in pairs:
            raise ValueError(f"duplicate key: {key}")
        pairs[key] = value.strip()
        if len(pairs) > PAIR_COUNT_LIMIT:
            raise ValueError("too many pairs")
    return pairs


def format_pairs(pairs):
    return ";".join(f"{key}={value}" for key, value in sorted(pairs.items()))


def get_int(pairs, key, default):
    if key not in pairs:
        return default
    try:
        return int(pairs[key])
    except ValueError:
        raise ValueError(f"value for {key} is not an integer") from None
