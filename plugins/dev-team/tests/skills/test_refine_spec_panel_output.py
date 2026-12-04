"""Tests for skills/refine-spec/scripts/panel_output.py.

Covers how a panelist's raw `.out`, `.err`, and `.skip` text becomes one of
three statuses (ran, skipped, failed), and which output shapes parse.
"""

from __future__ import annotations

import json
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import panel_output as po

FINDINGS = [{"category": "gap", "issue": "café — no refunds"}]
ENVELOPE = json.dumps({"findings": FINDINGS}, ensure_ascii=False)
FENCE = "`" * 3


def _status(output=None, error=None, skip=None) -> po.PanelStatus | None:
    return po.panel_status(output, error, skip)


@pytest.mark.parametrize(
    ("output", "error", "reason"),
    [
        ("this is not JSON", None, "unparseable output"),
        (
            f"{FENCE}json\n{ENVELOPE}\n{FENCE}\n{FENCE}json\n{ENVELOPE}\n{FENCE}",
            None,
            "unparseable output",
        ),
        (f"{FENCE}python\n{ENVELOPE}\n{FENCE}", None, "unparseable output"),
        ("", None, "unparseable output"),
        ("[1, 2]", None, "unparseable output"),
        (None, "agent crashed", "error: agent crashed"),
        (None, "agent\ncrashed\n  twice", "error: agent crashed twice"),
        (None, "timeout", "timeout"),
        ("{}", None, "missing findings"),
        ('{"findings": "none"}', None, "missing findings"),
        (
            '{"skipped": true, "findings": [{"a": 1}], "reason": "r"}',
            None,
            "skipped envelope carries findings",
        ),
        ('{"skipped": true}', None, "skipped envelope has no reason"),
        (ENVELOPE, "timeout", "timeout"),
    ],
)
def test_raw_result_that_cannot_be_used_marks_the_panelist_failed(
    output, error, reason
):
    status = _status(output=output, error=error)

    assert status == po.PanelStatus("failed", reason, None)


def test_skip_envelope_marks_the_panelist_skipped_with_its_reason():
    output = json.dumps({"skipped": True, "reason": "no user-facing surface"})

    assert _status(output=output) == po.PanelStatus(
        "skipped", "no user-facing surface", None
    )


def test_skip_file_marks_the_panelist_skipped_with_its_reason():
    assert _status(skip="no security surface") == po.PanelStatus(
        "skipped", "no security surface", None
    )


def test_a_result_wins_over_a_skip_reason():
    assert _status(output=ENVELOPE, skip="no security surface").status == "ran"


@pytest.mark.parametrize("error", ["", "  \n"])
def test_a_blank_error_file_is_no_error(error):
    assert _status(output=ENVELOPE, error=error) == po.PanelStatus(
        "ran", None, FINDINGS
    )
    assert _status(error=error) is None


def test_an_empty_skip_envelope_with_empty_findings_is_still_skipped():
    output = json.dumps({"skipped": True, "reason": "no UI", "findings": []})

    assert _status(output=output) == po.PanelStatus("skipped", "no UI", None)


def test_a_text_skipped_value_is_the_reason_when_no_reason_is_given():
    assert _status(output='{"skipped": "no UI"}') == po.PanelStatus(
        "skipped", "no UI", None
    )


def test_deeply_nested_json_is_unparseable_not_a_crash():
    assert _status(output="[" * 100000) == po.PanelStatus(
        "failed", "unparseable output", None
    )


def test_a_panelist_with_no_files_has_no_status():
    assert _status() is None
    assert _status(skip="   ") is None


def test_bare_json_with_a_findings_list_is_ran_with_those_findings():
    assert _status(output=ENVELOPE) == po.PanelStatus("ran", None, FINDINGS)


def test_an_empty_findings_list_is_ran():
    assert _status(output='{"findings": []}') == po.PanelStatus("ran", None, [])


def test_a_skipped_flag_that_is_false_is_a_normal_envelope():
    output = json.dumps({"skipped": False, "findings": FINDINGS})

    assert _status(output=output).status == "ran"


@pytest.mark.parametrize("label", ["json", "JSON", ""])
def test_envelope_inside_one_code_fence_after_prose_matches_the_bare_envelope(label):
    fenced = f"Here are my findings.\n{FENCE}{label}\n{ENVELOPE}\n{FENCE}\n"

    assert _status(output=fenced) == _status(output=ENVELOPE)


def test_crlf_line_endings_do_not_hide_a_code_fence():
    fenced = f"prose\r\n{FENCE}json\r\n{ENVELOPE}\r\n{FENCE}\r\n"

    assert _status(output=fenced) == _status(output=ENVELOPE)


def test_bare_json_that_holds_a_code_fence_in_a_string_still_parses():
    findings = [{"issue": f"uses {FENCE} blocks"}]
    output = json.dumps({"findings": findings})

    assert _status(output=output) == po.PanelStatus("ran", None, findings)


def test_parse_output_raises_on_text_that_is_not_json():
    with pytest.raises(ValueError, match="unparseable output"):
        po.parse_output("nothing here")
