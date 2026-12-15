"""The vet arm: vet's partition reviewer, run on each lens case with that case's own prompt (#2664).

vet builds a reviewer's prompt from the change: its core, the knowledge cards
whose `Scope:` matches the changed files, and a section index of the cards'
references. So the vet arm's system prompt differs from case to case. For each
case it is the partition reviewer's agent body followed by the knowledge prompt
that `plugins/vet/scripts/build_prompt.py` builds for that case's files, for
the partition that holds the validated lens's card. The case's task stays the
user prompt, as for every other arm.

The arm runs one partition reviewer per trial. A real `/vet` run also
dispatches the other partition when one of its cards applies; that reviewer's
cost is not in this arm's.

The section index points at the snapshot's knowledge directory, which holds
the same files that vet ships in `knowledge/reference/`.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from model_effort.agent_file import AgentFrontmatterError, load_agent_file
from model_effort.agent_spec import build_agent_spec
from model_effort.arm import Arm, SystemPrompt
from model_effort.errors import UsageError
from model_effort.fixtures import ResolvedFixture
from model_effort.paths import REPO_ROOT, relative_to_repo

VET_LABEL = "vet"
VET_ROOT = REPO_ROOT / "plugins" / "vet"
VET_AGENTS_DIR = VET_ROOT / "agents"
VET_SCRIPTS_DIR = VET_ROOT / "scripts"
#: The partition reviewer for each partition.
REVIEWER = {"changed-code": "changed-code-vetter", "system": "system-vetter"}
#: Where the trial's copy of the knowledge files lives, as the prompt names it.
SNAPSHOT_KNOWLEDGE = "${CLAUDE_PLUGIN_ROOT}/knowledge/"


def _vet_modules():
    if str(VET_SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(VET_SCRIPTS_DIR))
    import build_prompt
    import select_cards

    return build_prompt, select_cards


def _case_files(fixture: ResolvedFixture) -> tuple[Path, list[str]]:
    """The root to probe from and the case's file paths relative to it."""
    if fixture.path.is_dir():
        files = sorted(
            p.relative_to(fixture.path).as_posix()
            for p in fixture.path.rglob("*")
            if p.is_file()
        )
        return fixture.path, files
    return fixture.path.parent, [fixture.path.name]


def build_vet_arm(lens: str, fixtures: Sequence[ResolvedFixture]) -> Arm:
    """The vet arm for `lens`'s cases, each with its own prompt.

    The arm's base prompt is the longest case prompt, so a size-based estimate
    prices every trial at least at its real prompt size.

    Raises:
        UsageError: `lens` has no vet card, a vet agent file or card is
            unusable, or no case gets a prompt.
    """
    build_prompt, select_cards = _vet_modules()
    try:
        cards = {
            c.lens: c for c in select_cards.load_cards(select_cards.DEFAULT_CARDS_DIR)
        }
    except select_cards.CardError as error:
        raise UsageError(f"cannot read vet's cards: {error}") from error
    if lens not in cards:
        raise UsageError(f"vet has no card for lens {lens!r}")
    partition = cards[lens].partition
    reviewer = REVIEWER[partition]
    try:
        agent = load_agent_file(reviewer, VET_AGENTS_DIR)
        spec = build_agent_spec(reviewer, agent)
    except (LookupError, AgentFrontmatterError) as error:
        raise UsageError(f"cannot load vet agent {reviewer!r}: {error}") from error

    case_prompts = []
    for fixture in fixtures:
        root, files = _case_files(fixture)
        try:
            knowledge = build_prompt.knowledge_prompt(
                partition, files, None, root, reference_dir=SNAPSHOT_KNOWLEDGE
            )
        except select_cards.CardError as error:
            raise UsageError(f"vet prompt for case {fixture.stem}: {error}") from error
        if knowledge:
            text = f"{spec.system_prompt.rstrip()}\n\n{knowledge}"
            case_prompts.append(
                (fixture.stem, SystemPrompt(text, relative_to_repo(agent.path)))
            )
    if not case_prompts:
        raise UsageError(f"no vet card applies to any case of lens {lens!r}")
    base = max((p for _stem, p in case_prompts), key=lambda p: len(p.text))
    return Arm(VET_LABEL, spec.model, spec.effort, base, tuple(case_prompts))
