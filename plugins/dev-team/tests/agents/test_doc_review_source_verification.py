"""Structural wiring check: doc-review.md -> source-verification.

doc-review's scope already covers doc accuracy, so it is the internal
consumer wired to /source-verification's claim-extraction/verification
procedure for claims about external APIs/tools — otherwise the skill ships
orphaned. The checks parse the agent's frontmatter and resolve the paths its
Detect section names; they do not pin wording.
"""

from __future__ import annotations

import re
import sys

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
AGENT = PLUGIN_ROOT / "agents" / "doc-review.md"

sys.path.insert(0, str(PLUGIN_ROOT / "hooks" / "lib"))

import minimal_yaml  # type: ignore[import-not-found]

_SKILL_PATH_REF = re.compile(
    r"\$\{CLAUDE_PLUGIN_ROOT\}/(skills/source-verification/SKILL\.md)"
)


def _text() -> str:
    return AGENT.read_text(encoding="utf-8")


def test_references_source_verification_skill() -> None:
    frontmatter = minimal_yaml.parse_yaml(
        minimal_yaml.extract_frontmatter_block(_text())
    )
    assert "source-verification" in frontmatter["skills"]
    assert (PLUGIN_ROOT / "skills" / "source-verification" / "SKILL.md").is_file()


def test_source_verification_reference_is_in_detect_section() -> None:
    text = _text()
    assert "## Detect" in text
    detect_section = text.split("## Detect", 1)[1].split("\n## Self-Challenge", 1)[0]
    refs = _SKILL_PATH_REF.findall(detect_section)
    assert refs, "Detect section names no ${CLAUDE_PLUGIN_ROOT} path to the skill"
    for ref in refs:
        assert (PLUGIN_ROOT / ref).is_file(), ref
