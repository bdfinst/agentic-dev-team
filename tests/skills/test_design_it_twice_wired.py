"""The design-it-twice skill's advertised Architect trigger is actually wired.

An agent's `## Skills` section is the wiring for a skill's "also use when
the Architect agent ..." promise, so architect.md must link design-it-twice
or the trigger is dead.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

PLUGIN = REPO_ROOT / "plugins" / "dev-team"
ARCHITECT_PATH = PLUGIN / "agents" / "architect.md"
ARCHITECT = ARCHITECT_PATH.read_text(encoding="utf-8")


def test_architect_links_an_existing_design_it_twice_skill():
    links = re.findall(r"\]\(([^)]*design-it-twice[^)]*)\)", ARCHITECT)
    assert links, "architect.md links no design-it-twice skill"
    assert all((ARCHITECT_PATH.parent / link).is_file() for link in links), links
