"""The ESLint template shows the dev-team config wired first and sets the overlapping rule.

A flat config replaces a rule's options instead of merging them, so a project
that also sets `no-restricted-syntax` (the `/project-init` JavaScript template
does) silently drops the dev-team selectors. The README shows the wiring; the
template config sets that rule and repeats the wiring in its header comment.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

ESLINT_TEMPLATES = REPO_ROOT / "plugins" / "dev-team" / "templates" / "eslint"
README = ESLINT_TEMPLATES / "README.md"
CONFIG = ESLINT_TEMPLATES / "payload" / "eslint.devteam.config.js"
WIRE = "export default [...devteam, ...yourConfig];"


def test_readme_shows_the_dev_team_config_first():
    assert WIRE in README.read_text(encoding="utf-8"), f"README must show {WIRE!r}"


def test_template_config_sets_no_restricted_syntax_and_shows_the_dev_team_first_wiring():
    config = CONFIG.read_text(encoding="utf-8")
    assert re.search(r'"no-restricted-syntax":\s*\[', config), (
        "the template config must set no-restricted-syntax"
    )
    assert WIRE in config, f"the template config must show {WIRE!r}"
