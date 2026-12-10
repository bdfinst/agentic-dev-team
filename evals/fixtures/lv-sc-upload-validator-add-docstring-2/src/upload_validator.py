import math

MAX_UPLOAD_BYTES = 5_242_880
MAX_FILES = 3
MAX_NAME_LENGTH = 100
BYTES_PER_KB = 1024
ALLOWED_TYPES = frozenset({"png", "jpg", "pdf"})


def stored_name(filename):
    stem, _, extension = filename.lower().replace(" ", "-").rpartition(".")
    keep = MAX_NAME_LENGTH - len(extension) - 1
    return f"{stem[:keep]}.{extension}"


def upload(files):
    """Upload."""
    if len(files) > MAX_FILES:
        return 400, {"error": "too many files"}
    stored = []
    for filename, size_bytes in files:
        extension = filename.rsplit(".", 1)[-1].lower()
        if extension not in ALLOWED_TYPES:
            return 415, {"error": "type not allowed"}
        if size_bytes > MAX_UPLOAD_BYTES:
            return 413, {"error": "file too large"}
        stored.append(stored_name(filename))
    return 201, {"stored": stored}


def describe_size(size_bytes):
    return f"{math.ceil(size_bytes / BYTES_PER_KB)} KB"
