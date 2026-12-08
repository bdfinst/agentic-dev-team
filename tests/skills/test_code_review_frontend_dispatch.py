"""/code-review dispatches the frontend-architecture lens on UI components.

Three contracts:

1. When frontend component files are in the target set, /code-review's agent
   roster includes component-architecture-review (the agent behind
   /frontend-architecture), so component reuse/composition findings surface in
   an ordinary review — not only when the user runs /frontend-architecture.
   Under the self-declared scope system the trigger is defined in the agent's
   own ``scope:`` frontmatter, not hardcoded in this skill.
2. Agent enumeration keys on the Review Agents section of
   knowledge/agent-registry.md — not on the retired `Model tier:` body line,
   which no shipped agent carries (see test_agent_audit_effort.py).
3. component-architecture-review declares the canonical frontend file-type
   globs in its own frontmatter so the dispatch rule travels with the agent.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

PLUGIN_ROOT = REPO_ROOT / "plugins" / "dev-team"
AGENTS = PLUGIN_ROOT / "agents"
SKILLS = PLUGIN_ROOT / "skills"
CODE_REVIEW = (SKILLS / "code-review" / "SKILL.md").read_text(encoding="utf-8")
REVIEW_AGENT = (SKILLS / "review-agent" / "SKILL.md").read_text(encoding="utf-8")
FRONTEND_ARCH = (SKILLS / "frontend-architecture" / "SKILL.md").read_text(
    encoding="utf-8"
)
COMPONENT_ARCH_REVIEW = (AGENTS / "component-architecture-review.md").read_text(
    encoding="utf-8"
)


def test_code_review_names_an_existing_component_architecture_review_agent():
    assert "component-architecture-review" in CODE_REVIEW
    assert (AGENTS / "component-architecture-review.md").is_file()


def test_code_review_names_the_frontend_component_file_types():
    # Under the self-declared scope system, the canonical file-type globs live
    # in the agent's own frontmatter rather than in the code-review skill.
    for ext in (".jsx", ".tsx", ".vue", ".svelte"):
        assert ext in COMPONENT_ARCH_REVIEW, (
            f"component-architecture-review agent frontmatter missing scope glob for {ext}"
        )


def test_code_review_enumerates_agents_from_an_existing_agent_registry():
    assert "agent-registry.md" in CODE_REVIEW
    assert (PLUGIN_ROOT / "knowledge" / "agent-registry.md").is_file()


# Safety rule: enumerate agents with Glob, never a Read of the agents directory.
# contract-pin: fix:c9795870
def test_code_review_enumeration_never_reads_the_agents_directory():
    # Step 3 must name a Read-safe mechanism; a bare agents/ Read throws
    # EISDIR (#841). The registry is the primary source; Glob is the only
    # sanctioned filesystem-listing fallback.
    assert 'Glob("agents/*.md")' in CODE_REVIEW
    assert "EISDIR" in CODE_REVIEW


# contract-pin: schema-field: retired Model tier agent body line that the review-agent skill must not key on
def test_review_agent_skill_does_not_key_on_retired_model_tier_line():
    assert "Model tier" not in REVIEW_AGENT


def test_frontend_architecture_points_at_the_existing_code_review_skill():
    assert "/code-review" in FRONTEND_ARCH
    assert (SKILLS / "code-review" / "SKILL.md").is_file()


# ---------------------------------------------------------------------------
# /code-review Step 3 resolves agent eligibility with the shared select_lenses.py.
# ---------------------------------------------------------------------------
def test_step3_invokes_the_shipped_select_lenses_script():
    referenced = re.findall(
        r"\$\{CLAUDE_PLUGIN_ROOT\}/(scripts/select_lenses\.py)", CODE_REVIEW
    )
    assert referenced, "code-review SKILL.md no longer invokes select_lenses.py"
    for rel in referenced:
        assert (PLUGIN_ROOT / rel).is_file(), rel


def test_step3_keeps_layered_gates_and_manifest_rule():
    # The shape/size gates and review-config honoring stay, layered on top.
    assert "change_shape.py" in CODE_REVIEW
    assert "change_size.py" in CODE_REVIEW
    assert "review-config.json" in CODE_REVIEW
    # Layering direction: resolver selection precedes the change-shape/size gates.
    assert CODE_REVIEW.index("select_lenses.py") < CODE_REVIEW.index("change_shape.py")


# contract-pin: command: /code-review Step 3 never hard-includes the ai-provenance-review agent, which select_lenses.py resolves
def test_step3_reconciled_ai_provenance_prose():
    # Old narrower ai-provenance prose is gone (it is Scope: always → resolver-governed).
    assert (
        "include `ai-provenance-review` whenever test files or production code"
        not in CODE_REVIEW
    )
