#!/usr/bin/env python3
"""Read and check the Microcks version pin in tool-detection.md.

The pin is the one `microcks-pin` fenced block in the contract-testing skill.
Generated tests copy their image references from it, so they read it with this
script instead of by eye:

    python3 microcks_pin.py <tool-detection.md>

Prints the pin as JSON. Exits 2 with a message on stderr when the file cannot be
read or the pin is missing, duplicated, or malformed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PIN_TAG = "microcks-pin"
PIN_KEYS = frozenset({"version", "uber", "uber-native", "async-minion"})
IMAGE_KEYS = PIN_KEYS - {"version"}
NATIVE_SUFFIX = "-native"
IMAGE_REGISTRY = "quay.io/microcks/"
#: The repository each pin key may name, under `IMAGE_REGISTRY`.
ALLOWED_IMAGE_BY_KEY = {
    "uber": "microcks-uber",
    "uber-native": "microcks-uber",
    "async-minion": "microcks-uber-async-minion",
}
DIGEST_SEPARATOR = "@"
#: The digest a pinned image reference must end with.
DIGEST_PATTERN = re.compile(r"@sha256:[0-9a-f]{64}$")
#: The line in the spike report that names the Microcks version it ran.
RUN_VERSION_PATTERN = re.compile(
    r"^Microcks version run: (\d+\.\d+\.\d+)$", re.MULTILINE
)
#: A fence is three or more backticks or tildes, indented at most three spaces.
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
EXIT_FAULT = 2


def _pin_blocks(text: str) -> list[str]:
    """The body of every fenced block whose info string starts with `PIN_TAG`.

    A fence closes only on a fence of the same character that is at least as
    long as the opener, so a four-backtick block can wrap a three-backtick
    example. An unclosed block yields nothing."""
    blocks: list[str] = []
    opener: tuple[str, int] | None = None
    info = ""
    body: list[str] = []
    for line in text.splitlines():
        fence = _FENCE.match(line)
        if opener is None:
            if fence:
                marks, info = fence.groups()
                opener = (marks[0], len(marks))
                body = []
            continue
        if (
            fence
            and fence.group(1)[0] == opener[0]
            and len(fence.group(1)) >= opener[1]
            and not fence.group(2).strip()
        ):
            if info.split()[:1] == [PIN_TAG]:
                blocks.append("\n".join(body))
            opener = None
            continue
        body.append(line)
    return blocks


VERSION_PATTERN = re.compile(r"\d+\.\d+\.\d+")


def image_tag_matches(tag: str, version: str, native: bool | None = None) -> bool:
    """Whether an image tag is `version`, or `version` plus the native suffix.

    `native=True` accepts only the native tag, `native=False` only the plain
    tag, and `None` accepts either."""
    plain, native_tag = version, version + NATIVE_SUFFIX
    accepted = {True: [native_tag], False: [plain], None: [plain, native_tag]}
    return tag in accepted[native]


def parse_pin(text: str) -> dict[str, str]:
    """The single `microcks-pin` block as a key-to-value map. Raises
    `ValueError` when the text holds no pin block or more than one, when the
    keys differ from `PIN_KEYS`, when an image is not under `IMAGE_REGISTRY`,
    when an image has no `@sha256:<64 hex>` digest or a malformed one, when
    the repository is not the one `ALLOWED_IMAGE_BY_KEY` names for its key, or
    when the version is not three dotted numbers, a key repeats, or
    when an image tag does not match the pinned version. Only the pin needs a
    digest: `image_tag_matches` takes a bare tag, so a text that names tags
    without digests (the spike report) still checks out."""
    blocks = _pin_blocks(text)
    if len(blocks) != 1:
        raise ValueError(f"expected one {PIN_TAG} block, found {len(blocks)}")
    pin = {}
    for line in blocks[0].splitlines():
        key, _, value = line.partition(":")
        if key.strip() in pin:
            raise ValueError(f"pin key {key.strip()!r} appears twice")
        pin[key.strip()] = value.strip()
    if set(pin) != PIN_KEYS:
        raise ValueError(f"pin keys {sorted(pin)} differ from {sorted(PIN_KEYS)}")
    version = pin["version"]
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"version {version!r} is not <major>.<minor>.<patch>")
    for key in sorted(IMAGE_KEYS):
        ref = pin[key]
        if not ref.startswith(IMAGE_REGISTRY):
            raise ValueError(f"{key} image is not under {IMAGE_REGISTRY}")
        if DIGEST_SEPARATOR not in ref:
            raise ValueError(f"{key} image has no digest")
        digest = DIGEST_PATTERN.search(ref)
        if digest is None:
            raise ValueError(f"{key} digest is malformed")
        name, _, tag = ref[len(IMAGE_REGISTRY) : digest.start()].partition(":")
        if name != ALLOWED_IMAGE_BY_KEY[key]:
            raise ValueError(f"{key} image {name!r} is not an allowed image")
        if not image_tag_matches(tag, version, native=key == "uber-native"):
            raise ValueError(f"{key} tag {tag!r} does not match version {version}")
    return pin


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tool_detection", type=Path, help="path to tool-detection.md")
    args = parser.parse_args(argv)
    try:
        pin = parse_pin(args.tool_detection.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        print(f"microcks_pin: {args.tool_detection}: {error}", file=sys.stderr)
        return EXIT_FAULT
    print(json.dumps(pin, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
