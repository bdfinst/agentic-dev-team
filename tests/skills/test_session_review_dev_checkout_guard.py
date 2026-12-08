"""#1779 — `/session-review`'s core dependency used to be dev-checkout-only
(`scripts/session_extract.py`), so a downstream install would hit a raw
`FileNotFoundError`. #2046/#2047 close #1779 at the root instead of guarding
it per-invocation: `session_report.py --profile maintainer` ships inside the
plugin package, so core extraction (Steps 0, 2, 3, 4, 5, 6) runs on every
install, not just this monorepo's own checkout.

What genuinely remains monorepo-only (by design, ADR 0032 Category 2 --
self-referential to this marketplace repo's own cross-machine telemetry
database) is `--cross-machine` sync/rollup (`telemetry-sync.sh`) and the
raw-log semantic tier it gates (`eval_rawlog.py`) -- both already opt-in and
off by default. This file now pins THAT narrower guard, replacing the old
whole-skill dev-checkout guard #1779 originally needed.
"""

from __future__ import annotations

import re

from skill_doc_helpers import (
    INVOCATION_RE,
    PLUGIN_ROOT,
    collapsed,
    frontmatter_fields,
    help_text,
)

SESSION_REVIEW = (PLUGIN_ROOT / "skills" / "session-review" / "SKILL.md").read_text(
    encoding="utf-8"
)

SESSION_REPORT = "scripts/session_report.py"

_PRE_FLIGHT_HEADING_RE = r"Pre-flight — session_report\.py ships.*?(?=###|\Z)"


def test_pre_flight_section_names_the_shipped_maintainer_profile_entry_point():
    body = collapsed(SESSION_REVIEW)
    section = re.search(_PRE_FLIGHT_HEADING_RE, body, flags=re.DOTALL)
    assert section, "expected a Pre-flight section before Step 0/2"
    assert "session_report.py --profile maintainer" in section.group(0)
    assert "shipped" in section.group(0)


def test_pre_flight_section_scopes_the_remaining_guard_to_cross_machine_and_rawlog():
    body = collapsed(SESSION_REVIEW)
    section = re.search(_PRE_FLIGHT_HEADING_RE, body, flags=re.DOTALL)
    assert section
    assert "--cross-machine" in section.group(0)
    assert "eval_rawlog.py" in section.group(0)
    assert "monorepo dev checkout" in section.group(0)


def _bash_patterns() -> set[str]:
    granted = frontmatter_fields(SESSION_REVIEW)["allowed-tools"]
    patterns = {
        p.strip()
        for group in re.findall(r"Bash\(([^)]*)\)", granted)
        for p in group.split(",")
    }
    assert patterns, "session-review frontmatter grants no Bash patterns"
    return patterns


def test_parsed_allowed_tools_grant_test_and_echo_for_the_guard():
    assert {"test *", "echo *"} <= _bash_patterns()


def test_parsed_allowed_tools_grant_bash_for_telemetry_sync():
    assert "bash *" in _bash_patterns()


def test_core_extract_step_runs_the_shipped_session_report_with_a_maintainer_profile():
    """Step 2 (Extract) must run the shipped session_report.py, not the
    retired, monorepo-only session_extract.py."""
    body = collapsed(SESSION_REVIEW)
    calls = [
        (script, rest)
        for line in SESSION_REVIEW.splitlines()
        for script, rest in INVOCATION_RE.findall(line)
        if script == SESSION_REPORT
    ]
    assert calls, "the skill runs no session_report.py"
    profiles = [re.search(r"(?<![\w-])--profile (\S+)", rest) for _, rest in calls]
    assert [m and m.group(1) for m in profiles] == ["maintainer"] * len(calls)
    assert (PLUGIN_ROOT / SESSION_REPORT).is_file()
    profile_choices = re.search(r"--profile \{([^}]*)\}", help_text(SESSION_REPORT))
    assert profile_choices, "session_report.py --help shows no --profile choices"
    assert "maintainer" in profile_choices.group(1).split(",")
    assert "session_extract.py" not in body
