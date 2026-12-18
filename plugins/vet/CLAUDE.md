# vet — validate code changes with knowledge loaded per change

Experimental. vet validates a change with a few broad reviewers instead of one agent per lens. Each reviewer carries a small core and only the knowledge cards that match the changed files. It exists to compare that architecture against dev-team's review roster ([#2664](https://github.com/bdfinst/agentic-dev-team/issues/2664)). vet reviews without dev-team. Only the PR gate and `--paired` use dev-team, when it is installed.

## Command

`/vet [--base <ref>] [--json] [--paired] [--group-budget <tokens>]` validates the current branch's change against `<ref>` (default `origin/main`). `--paired` also runs `/dev-team:code-review` on the same diff, for comparison.

## Components

- `knowledge/core.md`: the method, rules, self-challenge, and output contract that every reviewer prompt starts with.
- `knowledge/cards/<lens>.md`: one card per dev-team lens. A card holds the lens's `Scope:` declaration, `Context needs`, references, severity rubric, and checklist. Generated from dev-team's agent files; do not edit by hand.
- `knowledge/reference/`: the dev-team knowledge files the cards cite, and `index.json`, their section index. Copied by the same generator; do not edit by hand.
- `scripts/select_cards.py`: picks the cards whose `Scope:` matches the changed files, grouped by partition, with token counts.
- `scripts/build_prompt.py`: builds one partition reviewer's prompt: the core, the selected cards, the section index of their references, the `REVIEW-CONTEXT.md` files that apply, and the change.
- `scripts/merge_results.py`: merges the reviewers' JSON into one report.
- `scripts/record_run.py`: appends one engine's run to `.claude/metrics/review-engine-runs.jsonl`.
- `scripts/compare_engines.py`: pairs vet's and code-review's runs on each diff and compares their findings and cost.
- `agents/changed-code-vetter.md`, `agents/system-vetter.md`: the partition reviewers.

## Partitions

- `changed-code`: cards whose lens needs `diff-only` or `full-file` context.
- `system`: cards whose lens needs `project-structure` context.

## Path-scoped review context

A `REVIEW-CONTEXT.md` at the project root applies to every change. One in a subdirectory applies only when a changed file is under that subdirectory, and comes after the root file in the prompt.
