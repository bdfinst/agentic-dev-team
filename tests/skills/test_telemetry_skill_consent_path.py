"""Content-guard: telemetry/SKILL.md documents home-scoped consent only
(#1405, Slice 1 Step 1.5).

Asserts the skill's on/off/status/report instructions read and write
~/.claude/telemetry.json exclusively, and reference
~/.claude/metrics/telemetry.jsonl (never the bare project-scoped
metrics/telemetry.jsonl), matching the paths the telemetry hook and its
consent helper use.
"""

from __future__ import annotations

import re

from skill_doc_helpers import PLUGIN_ROOT

TELEMETRY_SKILL = PLUGIN_ROOT / "skills" / "telemetry" / "SKILL.md"


def _text() -> str:
    return TELEMETRY_SKILL.read_text()


def test_home_scoped_consent_file_path_is_the_one_telemetry_consent_reads():
    consent = (PLUGIN_ROOT / "hooks" / "lib" / "telemetry_consent.py").read_text()
    assert 'Path.home() / ".claude" / "telemetry.json"' in consent
    assert "~/.claude/telemetry.json" in _text()


def test_home_scoped_telemetry_jsonl_path_is_the_one_telemetry_writes():
    hook = (PLUGIN_ROOT / "hooks" / "telemetry.py").read_text()
    assert "~/.claude/metrics/telemetry.jsonl" in hook
    assert "~/.claude/metrics/telemetry.jsonl" in _text()


def test_every_telemetry_jsonl_reference_is_home_scoped():
    # A bare "metrics/telemetry.jsonl" (no ~/.claude/ or $HOME/.claude/ prefix)
    # would mean a stale project-scoped path slipped back in.
    references = re.findall(r"(\S*)metrics/telemetry\.jsonl", _text())
    assert references
    assert all(prefix.endswith(".claude/") for prefix in references), references


def test_every_telemetry_json_consent_reference_is_home_scoped():
    # Every ".claude/telemetry.json" reference must be ~/.claude/telemetry.json,
    # never the bare project-relative form.
    references = re.findall(r"(\S*)\.claude/telemetry\.json", _text())
    assert references
    assert all(prefix.endswith("~/") for prefix in references), references


# contract-pin: command: DEV_TEAM_TELEMETRY env var, which hooks/telemetry.py ignores, so the skill must not tell users to set it
def test_no_dev_team_telemetry_env_var_mentions():
    assert "DEV_TEAM_TELEMETRY" not in _text()
