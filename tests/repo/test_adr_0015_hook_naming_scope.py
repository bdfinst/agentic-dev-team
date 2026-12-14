"""ADR 0015 excludes `plugins/security-assessment/` from the Python migration.

The ADR names that plugin directory in its Non-goals; the path it names must
still exist, so the exclusion does not point at a plugin that was renamed or
removed.
"""

from __future__ import annotations

from _repo_root import REPO_ROOT

ADR_0015 = REPO_ROOT / "docs" / "adr" / "0015-bash-removal-complete.md"
EXCLUDED_PLUGIN = "plugins/security-assessment/"


def test_adr_0015_names_the_security_assessment_plugin_dir_that_exists() -> None:
    assert EXCLUDED_PLUGIN in ADR_0015.read_text(encoding="utf-8")
    assert (REPO_ROOT / EXCLUDED_PLUGIN).is_dir()
