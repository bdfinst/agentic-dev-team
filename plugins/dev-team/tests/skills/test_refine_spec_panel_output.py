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

import finding_schema as fs
import panel_output as po
import panel_roster
import validate_findings
import workdir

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


SECURITY_SPEC = (
    "Users sign in with an email and a password. "
    "The service stores each customer's API key in its config file."
)
STORED_KEY_QUOTE = "stores each customer's API key in its config file"
ENVELOPE_SUMMARY = "Two design-time concerns."
# Keys the envelope carries beyond the rubric's `reviewer` and `findings`.
ENVELOPE_ONLY_KEYS = ("summary", "threat_model")
# A key a panelist adds to a finding; the schema has no such field.
EXTRA_FINDING_KEY = "severity"
SECURITY_SOURCE = {
    "id": "S1",
    "kind": "file",
    "label": "specs/signin.md",
    "text_path": "sources/S1.txt",
    "load": "none",
}


def _security_finding(quote: str, issue: str) -> dict:
    return {
        "category": "gap",
        "issue": issue,
        "citations": [{"source": "S1", "quote": quote}],
        "consequence": "A leaked config file exposes every customer's key.",
        "alternative": {"text": fs.NO_ALTERNATIVE, "ruled_out_by": None},
        "classification": {
            "class": "inferable",
            "resolution": "Store the keys in a secrets manager.",
            "rationale": "A key in a config file is readable by anyone with the file.",
        },
        "suggested_rewrite": {
            "source": "S1",
            "target": quote,
            "action": "replace",
            "text": "reads each customer's API key from a secrets manager",
        },
        EXTRA_FINDING_KEY: "high",
    }


def _hand_written_security_envelope() -> str:
    """A hand-written security-engineer reply: the rubric envelope plus extra keys."""
    envelope = {
        "reviewer": panel_roster.SECURITY_PANELIST,
        "summary": ENVELOPE_SUMMARY,
        "threat_model": {"assets": ["API keys"], "actors": ["insider"]},
        "findings": [
            _security_finding(STORED_KEY_QUOTE, "API keys sit in a plain config file"),
            _security_finding(
                "a quote the spec does not hold", "Password rules are not stated"
            ),
        ],
    }
    return f"Here is my review.\n{FENCE}json\n{json.dumps(envelope)}\n{FENCE}\n"


def _validated_security_review(work_dir) -> dict:
    """Validate the hand-written envelope as the security panelist's output."""
    workdir.write_sources(
        work_dir,
        {
            "slug_hint": "signin",
            "rerun": "/refine-spec x.md",
            "sources": [SECURITY_SOURCE],
        },
        {"S1": SECURITY_SPEC},
    )
    panel_dir = work_dir / "panel"
    panel_dir.mkdir()
    (panel_dir / f"{panel_roster.SECURITY_PANELIST}.out").write_text(
        _hand_written_security_envelope(), encoding="utf-8"
    )
    validate_findings.validate(work_dir)
    return workdir.load_json(work_dir, "validated.json")


def test_a_security_envelope_with_extra_keys_is_ran_with_its_findings():
    status = _status(output=_hand_written_security_envelope())

    assert status is not None
    assert status.status == "ran"
    assert len(status.findings) == 2


def test_the_security_panelist_is_listed_as_ran(tmp_path):
    validated = _validated_security_review(tmp_path)

    assert validated["panel"][panel_roster.SECURITY_PANELIST] == {
        "status": "ran",
        "reason": None,
    }


def test_each_security_finding_is_listed_as_accepted_or_rejected(tmp_path):
    validated = _validated_security_review(tmp_path)

    (accepted,) = validated["accepted"]
    (rejected,) = validated["rejected"]
    assert accepted["issue"] == "API keys sit in a plain config file"
    assert accepted["raised_by"] == [panel_roster.SECURITY_PANELIST]
    assert accepted["classification"]["class"] == fs.INFERABLE
    assert accepted["alternative"]["text"] == fs.NO_ALTERNATIVE
    assert rejected["raised_by"] == [panel_roster.SECURITY_PANELIST]
    assert "not found" in rejected["reason"]


def test_keys_a_panelist_adds_to_an_envelope_or_a_finding_are_not_persisted(tmp_path):
    validated = _validated_security_review(tmp_path)
    stored = (tmp_path / "validated.json").read_text(encoding="utf-8")

    (accepted,) = validated["accepted"]
    assert EXTRA_FINDING_KEY not in accepted
    for key in ENVELOPE_ONLY_KEYS:
        assert key not in validated
        assert f'"{key}"' not in stored
    assert ENVELOPE_SUMMARY not in stored
