"""/agent-remove classifies an agent by its row in the agent registry, not its name."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEV_TEAM = ROOT / "plugins/dev-team"
SKILL = (ROOT / "plugins/marketplace-dev/skills/agent-remove/SKILL.md").read_text(
    encoding="utf-8"
)
ROW = re.compile(r"^\| [^|]+\| `agents/([a-z0-9-]+)\.md`", re.MULTILINE)


def classify(agent: str) -> set[str]:
    """Registry sections whose table has a row for this agent (the skill's rule)."""
    text = (DEV_TEAM / "knowledge/agent-registry.md").read_text(encoding="utf-8")
    found = set()
    for section in re.split(r"^## ", text, flags=re.MULTILINE):
        title = section.split("\n", 1)[0].strip()
        if title in ("Team Agents", "Review Agents") and agent in ROW.findall(section):
            found.add(title)
    return found


def test_every_shipped_agent_has_exactly_one_registry_classification():
    agents = sorted(p.stem for p in (DEV_TEAM / "agents").glob("*.md"))
    bad = {a: classify(a) for a in agents if len(classify(a)) != 1}
    assert bad == {}


def test_name_suffix_would_have_misclassified_these_review_agents():
    for name in ("spec-reviewer", "quality-reviewer", "ai-provenance-review"):
        assert classify(name) == {"Review Agents"}


def test_agent_remove_step_2_reads_a_registry_file_that_exists():
    step_2 = SKILL.split("### 2. Detect agent type")[1].split("### 3.")[0]
    refs = re.findall(r"\$PLUGIN/(knowledge/[\w.-]+\.md)", step_2)
    assert refs
    assert "knowledge/agent-registry.md" in refs
    assert [r for r in refs if not (DEV_TEAM / r).is_file()] == []


def test_registry_review_agents_include_names_the_suffix_rule_misses():
    review = {
        a
        for a in (p.stem for p in (DEV_TEAM / "agents").glob("*.md"))
        if classify(a) == {"Review Agents"}
    }
    assert {a for a in review if not a.endswith("-review")} >= {
        "spec-reviewer",
        "quality-reviewer",
    }
