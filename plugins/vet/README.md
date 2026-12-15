# vet

Experimental. vet validates a change with a few broad reviewers instead of one agent per lens. Each reviewer carries a small core and only the knowledge cards that match the changed files. It exists to compare that architecture against dev-team's review roster ([#2664](https://github.com/bdfinst/agentic-dev-team/issues/2664)). No runtime dependency on dev-team.

## Components

- `knowledge/cards/<lens>.md`: one card per dev-team lens. A card holds the lens's `Scope:` declaration, `Context needs`, severity rubric, and checklist. Generated from dev-team's agent files; do not edit by hand.
- `scripts/select_cards.py`: picks the cards whose `Scope:` matches the changed files, grouped by partition, with token counts. Run it as `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/select_cards.py" --files <paths>`.

## Partitions

- `changed-code`: cards whose lens needs `diff-only` or `full-file` context.
- `system`: cards whose lens needs `project-structure` context.

## Maintaining the cards

From the repository root:

```bash
python3 scripts/vet_build_cards.py          # regenerate after a dev-team lens changes
python3 scripts/vet_build_cards.py --check  # fail when a card is stale
```

Checklist items that dev-team tags `[MECHANICAL] rule: <id>` leave the card's checklist and are listed under "Tool-checked rules" instead.

## Budgets

`select_cards.py` defines `CARD_BUDGET` (one card) and `PARTITION_BUDGET` (the cards selected for one partition reviewer). They are provisional: they were set from the current card sizes, not from a measured baseline.
