"""Content-guard: telemetry/SKILL.md documents home-scoped consent only
(#1405, Slice 1 Step 1.5).

Asserts the skill's on/off/status/report instructions read and write
~/.claude/telemetry.json exclusively, and reference
~/.claude/metrics/telemetry.jsonl (never the bare project-scoped
metrics/telemetry.jsonl), matching the paths the telemetry hook and its
consent helper use.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

from skill_doc_helpers import PLUGIN_ROOT

TELEMETRY_SKILL = PLUGIN_ROOT / "skills" / "telemetry" / "SKILL.md"


def _text() -> str:
    return TELEMETRY_SKILL.read_text()


def _load_telemetry_hook():
    """The shipped hook module, loaded by path under a private name."""
    spec = importlib.util.spec_from_file_location(
        "telemetry_hook_under_test", PLUGIN_ROOT / "hooks" / "telemetry.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# contract-pin: path: ~/.claude/telemetry.json, the consent file hooks/lib/telemetry_consent.py reads, which the skill tells the user to write
def test_home_scoped_consent_file_path_is_the_one_telemetry_consent_reads():
    consent_file = _load_telemetry_hook().telemetry_consent._consent_path()
    assert f"~/{consent_file.relative_to(Path.home()).as_posix()}" in _text()


def test_home_scoped_telemetry_jsonl_path_is_the_one_telemetry_writes():
    hook = _load_telemetry_hook()
    hook_source = (PLUGIN_ROOT / "hooks" / "telemetry.py").read_text()
    assert '_home_metrics_dir() / "telemetry.jsonl"' in hook_source
    log_file = hook._home_metrics_dir() / "telemetry.jsonl"
    assert f"~/{log_file.relative_to(Path.home()).as_posix()}" in _text()


def test_every_telemetry_jsonl_reference_is_home_scoped():
    # A bare "metrics/telemetry.jsonl", or one under a project-scoped
    # ".claude/", would write telemetry into the user's repo.
    references = re.findall(r"(\S*)metrics/telemetry\.jsonl", _text())
    assert references
    assert all(
        prefix.endswith(("~/.claude/", "$HOME/.claude/")) for prefix in references
    ), references


def test_every_telemetry_json_consent_reference_is_home_scoped():
    # Every ".claude/telemetry.json" reference must be ~/.claude/telemetry.json,
    # never the bare project-relative form.
    references = re.findall(r"(\S*)\.claude/telemetry\.json", _text())
    assert references
    assert all(prefix.endswith("~/") for prefix in references), references


# contract-pin: command: DEV_TEAM_TELEMETRY env var, which hooks/telemetry.py ignores, so the skill must not tell users to set it
def test_no_dev_team_telemetry_env_var_mentions():
    assert "DEV_TEAM_TELEMETRY" not in _text()
