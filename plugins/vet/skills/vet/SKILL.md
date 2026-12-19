---
name: vet
description: >-
  Validate a code change with vet's partition reviewers: select the knowledge
  cards that match the changed files, dispatch one reviewer per partition, and
  merge their findings. Use when the user runs /vet, or asks to vet or validate
  a change with the vet plugin.
argument-hint: "[--base <ref>] [--json] [--paired] [--group-budget <tokens>]"
user-invocable: true
allowed-tools: >-
  Read, Write, Agent, Skill, Bash(git diff *), Bash(git merge-base *),
  Bash(git rev-parse *), Bash(python3 *), Bash(mktemp *),
  Bash(printenv DEV_TEAM_REVIEW_ENGINE)
---

# vet

Validate the current branch's change. Scripts decide which knowledge applies; the reviewers only judge.

## Step 1: Find the change

- `BASE` is the `--base` value. Otherwise it is `origin/main` if `git rev-parse --verify origin/main` succeeds, else `main`.
- Write the changed and added paths to temporary files:

  ```bash
  WORK=$(mktemp -d "${TMPDIR:-/tmp}/vet-XXXXXX")
  git diff --name-only --diff-filter=d "$BASE...HEAD" > "$WORK/changed.txt"
  git diff --name-only --diff-filter=A "$BASE...HEAD" > "$WORK/added.txt"
  ```

- If `changed.txt` is empty, report "Nothing to vet against `$BASE`." and stop.

## Step 2: Build one prompt per reviewer

`BUDGET` is the `--group-budget` value, default `4000`. Each partition's cards are split into groups of at most `BUDGET` tokens, and each group gets its own reviewer (#2715: fewer cards per reviewer caught more for less).

With `--group-budget 0`, each partition, `changed-code` and `system`, gets one reviewer instead. Its `LABEL` is the partition name:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/build_prompt.py" --partition <partition> \
  --files-from "$WORK/changed.txt" --added-from "$WORK/added.txt" \
  --base "$BASE" --root "$(git rev-parse --show-toplevel)" > "$WORK/<LABEL>.prompt"
```

Otherwise, list the groups:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/select_cards.py" \
  --files-from "$WORK/changed.txt" --added-from "$WORK/added.txt" \
  --root "$(git rev-parse --show-toplevel)" --group-budget "$BUDGET"
```

For each group `<k>` (counted from 1) under `groups.<partition>`, run the `build_prompt.py` command above with `--group-budget "$BUDGET" --group <k>` added. Its `LABEL` is `<partition>-<k>`.

- Exit 2: report the script's error and stop. Do not review without the cards.
- An empty prompt file: no card applies. Dispatch no reviewer for it.

## Step 3: Dispatch the reviewers

In one message, dispatch an `Agent` for each non-empty prompt, so the reviewers run in parallel:

- A `changed-code` prompt (including `changed-code-<k>`): `subagent_type: vet:changed-code-vetter`.
- A `system` prompt (including `system-<k>`): `subagent_type: vet:system-vetter`.

Pass the prompt file's content as the prompt, unchanged. Write each reviewer's final message to `$WORK/<LABEL>.result`.

## Step 4: Merge and report

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/merge_results.py" \
  changed-code="$WORK/changed-code.result" system="$WORK/system.result"
```

Pass one `<LABEL>="$WORK/<LABEL>.result"` argument for each reviewer you dispatched, and no other. Save the merged JSON to `$WORK/vet.json`. With `--json`, print it as it is. Otherwise, report the merged `summary` line, then the issues grouped by file, worst severity first, each as `severity lens file:line message`, with its `suggestedFix` beneath it.

## Step 5: Gate and record

`ROLE` is `gate` when `printenv DEV_TEAM_REVIEW_ENGINE` prints `vet` (case ignored), else `shadow`.

`CR_ROLE` is the other role: `shadow` when `ROLE` is `gate`, else `gate`.

With `--paired`, also review the same diff with `/dev-team:code-review`: invoke the `dev-team:code-review` skill with `--since $BASE --json`, and save its JSON output to `$WORK/code-review.json`. Its own step 9 writes the PR gate from its evidence; when vet gates, the gate write below comes after it, so vet's verdict is the last one.

Record each engine's run (the code-review line only with `--paired`):

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/record_run.py" --engine vet --role "$ROLE" \
  --result "$WORK/vet.json" --base "$BASE"
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/record_run.py" --engine code-review --role "$CR_ROLE" \
  --result "$WORK/code-review.json" --base "$BASE"
```

A failed record does not stop the review: report it.

When `ROLE` is `gate`, invoke the `dev-team:pr-review-gate` skill with `--overall <status>`: the merged `status`, with `skip` passed as `pass`. Report what it prints. Never write `.claude/memory/.pr-review-passed` yourself. When `ROLE` is `shadow`, do not invoke it.

`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compare_engines.py" --format markdown` reports the paired runs recorded so far.
