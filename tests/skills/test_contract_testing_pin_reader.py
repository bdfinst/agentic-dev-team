"""The shipped `microcks_pin` module: the pin parser and its command line. No
test starts a container or a network call."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR, PLUGIN_ROOT

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

from microcks_pin import PIN_TAG, parse_pin

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
PIN_SCRIPT = SKILL_DIR / "scripts" / "microcks_pin.py"
TOOLS_FILE = SKILL_DIR / "references" / "tool-detection.md"
CLI_TIMEOUT_SECONDS = 60
FAULT_EXIT_CODE = 2

DIGEST = "@sha256:" + "ab12" * 16
GOOD_PIN = (
    "version: 1.16.0\n"
    f"uber: quay.io/microcks/microcks-uber:1.16.0{DIGEST}\n"
    f"uber-native: quay.io/microcks/microcks-uber:1.16.0-native{DIGEST}\n"
    f"async-minion: quay.io/microcks/microcks-uber-async-minion:1.16.0{DIGEST}"
)


def pin_text(block: str, copies: int = 1) -> str:
    return f"```{PIN_TAG}\n{block}\n```\n" * copies


PIN_CASES = [
    pytest.param(None, "found 0", id="no pin block"),
    pytest.param(
        pin_text(GOOD_PIN, copies=2),
        "found 2",
        id="two pin blocks",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("microcks-uber:1.16.0@", "microcks-uber:latest@")),
        "uber tag 'latest' does not match version",
        id="latest tag",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("1.16.0-native", "1.16.0")),
        "uber-native tag",
        id="native tag without suffix",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("uber:1.16.0@", "uber:1.16.0-native@", 1)),
        "uber tag",
        id="plain tag with the native suffix",
    ),
    pytest.param(
        pin_text(
            f"version: 1.16.0\nuber: quay.io/microcks/microcks-uber:1.16.0{DIGEST}"
        ),
        "keys .* differ",
        id="missing images",
    ),
    pytest.param(
        pin_text(GOOD_PIN + f"\nextra: quay.io/microcks/microcks-uber:1.16.0{DIGEST}"),
        "keys .*extra.* differ",
        id="extra key",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace("quay.io/microcks/microcks-uber:", "docker.io/x/uber:", 1)
        ),
        "uber image is not under",
        id="wrong registry",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "", 1)),
        "uber image has no digest",
        id="missing digest",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "@sha256:abc123", 1)),
        "uber digest is malformed",
        id="short digest",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace(DIGEST, DIGEST.upper().replace("SHA256", "sha256"), 1)
        ),
        "uber digest is malformed",
        id="uppercase digest",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace(DIGEST, "@md5:" + "ab" * 16, 1)),
        "uber digest is malformed",
        id="digest of another algorithm",
    ),
    pytest.param(
        pin_text(
            GOOD_PIN.replace(
                "quay.io/microcks/microcks-uber:", "quay.io/microcks/evil:", 1
            )
        ),
        "uber image 'evil' is not an allowed image",
        id="repository outside the allow-list",
    ),
    pytest.param(
        pin_text(GOOD_PIN + "\nversion: 1.16.0"),
        "pin key 'version' appears twice",
        id="repeated key",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("version: 1.16.0", 'version: 1.16.0"; rm -rf', 1)),
        "is not <major>.<minor>.<patch>",
        id="version with a shell fragment",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("1.16.0", "latest")),
        "version 'latest' is not <major>.<minor>.<patch>",
        id="latest as the pinned version",
    ),
    pytest.param(
        pin_text(GOOD_PIN.replace("microcks-uber-async-minion:", "microcks-uber:", 1)),
        "async-minion image 'microcks-uber' is not an allowed image",
        id="repository allowed for another key",
    ),
]


@pytest.mark.parametrize(("text", "message_pattern"), PIN_CASES)
def test_pin_parser_rejects_a_pin_that_does_not_fit(text, message_pattern):
    with pytest.raises(ValueError, match=message_pattern):
        parse_pin(text if text is not None else "no block\n")


def test_pin_parser_accepts_a_matching_pin():
    assert parse_pin(pin_text(GOOD_PIN)) == {
        "version": "1.16.0",
        "uber": f"quay.io/microcks/microcks-uber:1.16.0{DIGEST}",
        "uber-native": f"quay.io/microcks/microcks-uber:1.16.0-native{DIGEST}",
        "async-minion": f"quay.io/microcks/microcks-uber-async-minion:1.16.0{DIGEST}",
    }


def test_pin_parser_ignores_a_pin_block_wrapped_in_a_longer_fence():
    wrapped = f"````markdown\n{pin_text(GOOD_PIN)}````\n"
    with pytest.raises(ValueError, match="found 0"):
        parse_pin(wrapped)


def run_pin_script(path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PIN_SCRIPT), str(path)],
        capture_output=True,
        text=True,
        timeout=CLI_TIMEOUT_SECONDS,
        check=False,
    )


def test_command_line_prints_the_shipped_pin_as_json():
    result = run_pin_script(TOOLS_FILE)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == parse_pin(
        TOOLS_FILE.read_text(encoding="utf-8")
    )


def test_command_line_prints_a_pin_it_was_given(tmp_path):
    file = tmp_path / "tool-detection.md"
    file.write_text(pin_text(GOOD_PIN), encoding="utf-8")
    result = run_pin_script(file)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["version"] == "1.16.0"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("no block\n", "found 0"),
        (
            pin_text(
                GOOD_PIN.replace("microcks-uber:1.16.0@", "microcks-uber:latest@")
            ),
            "tag 'latest'",
        ),
    ],
    ids=["no pin block", "latest tag"],
)
def test_command_line_exits_2_with_a_message_on_a_bad_pin(tmp_path, content, message):
    file = tmp_path / "tool-detection.md"
    file.write_text(content, encoding="utf-8")
    result = run_pin_script(file)
    assert (result.returncode, result.stdout) == (FAULT_EXIT_CODE, "")
    assert message in result.stderr
    assert str(file) in result.stderr


def test_command_line_exits_2_with_a_message_on_a_missing_file(tmp_path):
    missing = tmp_path / "absent.md"
    result = run_pin_script(missing)
    assert (result.returncode, result.stdout) == (FAULT_EXIT_CODE, "")
    assert str(missing) in result.stderr
