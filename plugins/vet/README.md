# vet

Experimental. vet validates a change with a few broad reviewers instead of one agent per lens. Each reviewer carries a small core and only the knowledge cards that match the changed files. It exists to compare that architecture against dev-team's review roster ([#2664](https://github.com/bdfinst/agentic-dev-team/issues/2664)). vet reviews without dev-team. Only the PR gate and `--paired` use dev-team, when it is installed.

## Install

vet ships in the `bfinster` marketplace with dev-team. It needs Claude Code, `git`, and Python 3.10 or later.

```bash
claude plugin marketplace add bdfinst/agentic-dev-team
claude plugin install vet@bfinster
```

vet reviews on its own. Install dev-team too (`claude plugin install dev-team@bfinster`) if you want `/vet` to open dev-team's PR gate or to run `--paired`. Use `--scope project` on both installs to enable them for one repository only.

## Use

Commit your work on a branch, then run:

```text
/vet
```

vet diffs the branch against `origin/main`, picks the knowledge cards that match the changed files, dispatches one reviewer per partition that has cards, and reports the merged findings by file, worst severity first. A partition with no matching card dispatches no reviewer.

Options:

- `--base <ref>`: diff against `<ref>` instead of `origin/main`.
- `--json`: print the merged result as JSON.
- `--paired`: also run `/dev-team:code-review` on the same diff and record both runs for comparison. Needs dev-team.
- `--group-budget <tokens>`: the most card tokens one reviewer carries, default 4000. Each partition's cards are split into groups of at most that size, with one reviewer per group. On the #2715 fixtures, this caught 33 of 35 planted defects against 30 for one reviewer per partition, at about 23% less per trial ([#2715](https://github.com/bdfinst/agentic-dev-team/issues/2715)). `--group-budget 0` gives one reviewer per partition.

To give the reviewers domain knowledge they cannot find in the code, add a `REVIEW-CONTEXT.md` (see [Path-scoped review context](#path-scoped-review-context)).

To let `/vet` open dev-team's PR gate, see [Using vet as the PR gate](#using-vet-as-the-pr-gate). To compare the two engines on your own work, see [Comparing vet with code-review on real work](#comparing-vet-with-code-review-on-real-work).

## Components

- `knowledge/core.md`: the method, rules, self-challenge, and output contract that every reviewer prompt starts with.
- `knowledge/cards/<lens>.md`: one card per dev-team lens. A card holds the lens's `Scope:` declaration, `Context needs`, references, severity rubric, and checklist. Generated from dev-team's agent files; do not edit by hand.
- `knowledge/reference/`: the dev-team knowledge files the cards cite, and `index.json`, their section index. Copied by the same generator; do not edit by hand.
- `scripts/select_cards.py`: picks the cards whose `Scope:` matches the changed files, grouped by partition, with token counts.
- `scripts/build_prompt.py`: builds one partition reviewer's prompt: the core, the selected cards, the section index of their references, the `REVIEW-CONTEXT.md` files that apply, and the change.
- `scripts/merge_results.py`: merges the reviewers' JSON into one report.
- `agents/changed-code-vetter.md`, `agents/system-vetter.md`: the partition reviewers.

## Partitions

- `changed-code`: cards whose lens needs `diff-only` or `full-file` context.
- `system`: cards whose lens needs `project-structure` context.

## Path-scoped review context

A `REVIEW-CONTEXT.md` at the project root applies to every change. One in a subdirectory applies only when a changed file is under that subdirectory, and comes after the root file in the prompt.

## Maintaining the cards

From the repository root:

```bash
python3 scripts/vet_build_cards.py          # regenerate after a dev-team lens or knowledge file changes
python3 scripts/vet_build_cards.py --check  # fail when a card is stale
```

Checklist items that dev-team tags `[MECHANICAL] rule: <id>` leave the card's checklist and are listed under "Tool-checked rules" instead.

## Budgets

`select_cards.py` defines `CARD_BUDGET` (one card) and `PARTITION_BUDGET` (the cards selected for one partition reviewer); `build_prompt.py` defines `CORE_BUDGET`. They are provisional: they were set from the current sizes, not from a measured baseline.

## Comparing vet with the roster

From the repository root, add the vet arm to a lens-validation run, then compare:

```bash
python3 scripts/lens_validation_run.py --lens <lens> --with-vet --estimate-only
python3 scripts/lens_validation_run.py --lens <lens> --with-vet   # after the estimate is approved
python3 scripts/vet_compare.py --runs evals/lens-validation/runs
```

Add `--vet-group-budget <tokens>` to the run to add the `vet-split` arm too: its reviewer carries only the card group that holds the lens's card, as `/vet --group-budget` would dispatch it. Pass the same `--vet-group-budget` to `vet_compare.py` to compare that arm with the roster.

The `vr-runner-*` cases are one multi-file Node.js project with one defect each, taken from defects `/vet` missed on a real branch ([#2715](https://github.com/bdfinst/agentic-dev-team/issues/2715)). Run them with `--lens` set to each case's lens (`correctness-review`, `concurrency-review`, `security-review`, `test-review`, `naming-review`, `doc-review`).

The vet arm runs the reviewer of the lens's partition on each of the lens's own cases, with the prompt vet builds for that case. `vet_compare.py` reports each lens's catches and false positives for the lens and for vet, the pooled catch rates, the mean cost per review of each architecture, and the #2664 AC 10 verdict. It exits 0 only when vet catches at least as much as the roster and costs less per review.

## Using vet as the PR gate

dev-team's PR gate blocks `gh pr create` until a review of the branch diff passes. Set `DEV_TEAM_REVIEW_ENGINE=vet` (for example in `.claude/settings.json` under `env`) to let `/vet` open it:

- dev-team's gate then counts a dispatch of `vet:changed-code-vetter` or `vet:system-vetter` as covering each roster lens vet has a card for in that partition. A lens vet has no card for still needs its own dev-team dispatch.
- `/vet` writes the gate file through dev-team's writer (the `dev-team:pr-review-gate` skill), which checks the dispatch ledger as it does for `/dev-team:code-review`.

Without the setting, `/vet` never writes the gate, and `/dev-team:code-review` gates as before.

## Comparing vet with code-review on real work

Run `/vet --paired` on each branch: one engine gates and the other reviews the same diff as a shadow. Each run appends one row to `.claude/metrics/review-engine-runs.jsonl` (no paths, code, or message text). Then:

```bash
python3 plugins/vet/scripts/compare_engines.py --format markdown \
  --cost .claude/metrics/cost-metering.jsonl
```

It pairs the two engines' latest runs on each diff and reports each engine's findings by severity, the findings both raised, and the findings only one raised. `--cost` adds each engine's reviewer cost per run from dev-team's cost meter.
