"""Every Microcks image the contract-testing skill names is the pinned one. One
scanner, `image_refs`, finds the references: the fenced-block checks use it to
require the exact pinned reference and to reject `latest`, and the leak check
uses it to find the version or an image outside the `microcks-pin` block. No test
starts a container or a network call."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from skill_doc_helpers import (
    CONTRACT_TESTING_SCRIPTS_DIR,
    PLUGIN_ROOT,
    all_fenced_blocks,
    fenced_blocks,
)

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from microcks_pin import IMAGE_KEYS, PIN_TAG, parse_pin

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
TOOLS_FILE = SKILL_DIR / "references" / "tool-detection.md"
LATEST_TAG = "latest"

# An image under the Microcks registry, or any image named `microcks-uber…`
# with an optional registry path before it, then an optional tag and an optional
# digest. The tag ends on a word character, so a sentence-final period is not
# part of it.
IMAGE_REF = re.compile(
    r"(?:quay\.io/microcks/[\w-]+|(?:[\w.-]+/)*microcks-uber[\w-]*)"
    r"(?::[\w.-]*\w)?(?:@sha256:[0-9a-f]+)?"
)
PINNED_IMAGE = "quay.io/microcks/microcks-uber:1.16.0@sha256:" + "ab12" * 16
SKILL_FILES = sorted(SKILL_DIR.rglob("*.md"))


@pytest.fixture(scope="module")
def pin() -> dict[str, str]:
    return parse_pin(TOOLS_FILE.read_text(encoding="utf-8"))


def image_refs(text: str) -> list[str]:
    """Each Microcks image reference in `text`, in order."""
    return IMAGE_REF.findall(text)


def fenced_image_refs(text: str) -> list[str]:
    """Each Microcks image reference inside a fenced block of `text`."""
    return [ref for body in all_fenced_blocks(text) for ref in image_refs(body)]


def latest_refs(refs: list[str]) -> list[str]:
    """The references whose tag is `latest`."""
    return [ref for ref in refs if ref.partition("@")[0].endswith(f":{LATEST_TAG}")]


def unpinned_refs(refs: list[str], pin: dict[str, str]) -> list[str]:
    """The references that are not one of the pin's image references, digest included."""
    pinned = {pin[key] for key in IMAGE_KEYS}
    return [ref for ref in refs if ref not in pinned]


def pin_leaks(text: str, pin: dict[str, str]) -> list[str]:
    """The pinned version and each Microcks image reference that `text` names
    outside its `microcks-pin` block."""
    for body in fenced_blocks(text, PIN_TAG):
        text = text.replace(body, "")
    leaks = image_refs(text)
    if re.search(rf"(?<![\d.]){re.escape(pin['version'])}(?!\d|\.\d)", text):
        leaks.append(pin["version"])
    return leaks


def fenced_refs_by_file(skill_files: list[Path]) -> dict[str, list[str]]:
    return {
        path.name: fenced_image_refs(path.read_text(encoding="utf-8"))
        for path in skill_files
    }


def test_the_skill_directory_holds_every_markdown_file_to_scan():
    names = {path.name for path in SKILL_FILES}
    assert {
        "SKILL.md",
        "tool-detection.md",
        "consumer-tests.md",
        "provider-tests.md",
        "report-and-rerun.md",
        "run-rules.md",
        "contract-artifacts.md",
    } <= names


def test_the_file_scans_fail_on_a_skill_file_that_names_a_latest_image(tmp_path, pin):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```\ndocker run quay.io/microcks/microcks-cli:latest\n```\n", encoding="utf-8"
    )
    found = fenced_refs_by_file([doc])
    assert latest_refs(found["doc.md"]) == ["quay.io/microcks/microcks-cli:latest"]
    assert unpinned_refs(found["doc.md"], pin) == found["doc.md"]


def test_no_fenced_block_in_the_skill_uses_the_latest_tag():
    found = fenced_refs_by_file(SKILL_FILES)
    assert {
        name: latest_refs(refs) for name, refs in found.items() if latest_refs(refs)
    } == {}


def test_every_fenced_image_reference_in_the_skill_is_the_pinned_one(pin):
    found = fenced_refs_by_file(SKILL_FILES)
    unpinned = {name: unpinned_refs(refs, pin) for name, refs in found.items()}
    assert {name: refs for name, refs in unpinned.items() if refs} == {}


def test_no_skill_file_names_the_pinned_version_or_an_image_outside_the_pin(pin):
    leaks = {
        path.name: pin_leaks(path.read_text(encoding="utf-8"), pin)
        for path in SKILL_FILES
    }
    assert {name: found for name, found in leaks.items() if found} == {}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Run microcks-uber:1.16.0 now.", ["microcks-uber:1.16.0"]),
        ("microcks-uber-async-minion:latest.", ["microcks-uber-async-minion:latest"]),
        (PINNED_IMAGE, [PINNED_IMAGE]),
        (
            "docker.io/evil/microcks-uber:1.16.0",
            ["docker.io/evil/microcks-uber:1.16.0"],
        ),
        ("microcks-uber", ["microcks-uber"]),
        ("No image here.", []),
    ],
)
def test_image_scan_finds_each_reference_whole(text, expected):
    assert image_refs(text) == expected


def test_image_scan_reads_only_fenced_blocks_when_asked():
    text = f"Prose microcks-uber:9.9.9\n```bash\ndocker run {PINNED_IMAGE}\n```\n"
    assert fenced_image_refs(text) == [PINNED_IMAGE]


@pytest.mark.parametrize(
    ("ref", "is_latest"),
    [
        ("quay.io/microcks/microcks-uber:latest", True),
        ("quay.io/microcks/microcks-uber:latest@sha256:" + "ab12" * 16, True),
        (PINNED_IMAGE, False),
        ("quay.io/microcks/microcks-uber:1.16.0-latest", False),
        ("quay.io/microcks/microcks-uber", False),
    ],
)
def test_latest_scan_flags_only_a_latest_tag(ref, is_latest):
    assert latest_refs([ref]) == ([ref] if is_latest else [])


@pytest.fixture
def fake_pin() -> dict[str, str]:
    return {
        "version": "1.16.0",
        "uber": PINNED_IMAGE,
        "uber-native": PINNED_IMAGE.replace("1.16.0", "1.16.0-native"),
        "async-minion": PINNED_IMAGE.replace(
            "microcks-uber:", "microcks-uber-async-minion:"
        ),
    }


@pytest.mark.parametrize(
    ("ref", "pinned"),
    [
        (PINNED_IMAGE, True),
        ("quay.io/microcks/microcks-uber:1.16.0", False),
        ("quay.io/microcks/microcks-uber:latest", False),
        ("quay.io/microcks/microcks-uber:1.15.0@sha256:" + "ab12" * 16, False),
        (PINNED_IMAGE.replace("ab12", "cd34"), False),
        ("quay.io/microcks/microcks-uber", False),
    ],
)
def test_pin_check_accepts_only_a_reference_equal_to_a_pin_image(fake_pin, ref, pinned):
    assert unpinned_refs([ref], fake_pin) == ([] if pinned else [ref])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Run microcks-uber:1.16.0 now.", ["microcks-uber:1.16.0", "1.16.0"]),
        (
            "Use microcks-uber-async-minion:latest.",
            ["microcks-uber-async-minion:latest"],
        ),
        ("Microcks 1.16.0 is pinned.", ["1.16.0"]),
        ("It is pinned to 1.16.0.", ["1.16.0"]),
        ("Microcks v1.16.0 is pinned.", ["1.16.0"]),
        ("Version 11.16.05 is not it.", []),
        ("No version here.", []),
        (f"```{PIN_TAG}\nversion: 1.16.0\nuber: {PINNED_IMAGE}\n```\n", []),
    ],
)
def test_pin_leak_scan_flags_a_version_or_image_outside_the_pin_block(
    text, expected, fake_pin
):
    assert pin_leaks(text, fake_pin) == expected
