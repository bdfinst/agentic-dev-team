---
name: vet
description: >-
  Validate a code change with vet's partition reviewers: select the knowledge
  cards that match the changed files, dispatch one reviewer per partition, and
  merge their findings. Use when the user runs /vet, or asks to vet or validate
  a change with the vet plugin.
argument-hint: "[--base <ref>] [--json]"
user-invocable: true
allowed-tools: >-
  Read, Write, Agent, Bash(git diff *), Bash(git merge-base *),
  Bash(git rev-parse *), Bash(python3 *), Bash(mktemp *)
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

## Step 2: Build one prompt per partition

For each partition, `changed-code` and `system`:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/build_prompt.py" --partition <partition> \
  --files-from "$WORK/changed.txt" --added-from "$WORK/added.txt" \
  --base "$BASE" --root "$(git rev-parse --show-toplevel)" > "$WORK/<partition>.prompt"
```

- Exit 2: report the script's error and stop. Do not review without the cards.
- An empty prompt file: no card applies to that partition. Dispatch no reviewer for it.

## Step 3: Dispatch the reviewers

In one message, dispatch an `Agent` for each non-empty prompt, so the reviewers run in parallel:

- `changed-code` prompt: `subagent_type: vet:changed-code-vetter`.
- `system` prompt: `subagent_type: vet:system-vetter`.

Pass the prompt file's content as the prompt, unchanged. Write each reviewer's final message to `$WORK/<partition>.result`.

## Step 4: Merge and report

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/merge_results.py" \
  changed-code="$WORK/changed-code.result" system="$WORK/system.result"
```

Name only the partitions you dispatched. With `--json`, print the merged JSON as it is. Otherwise, report the merged `summary` line, then the issues grouped by file, worst severity first, each as `severity lens file:line message`, with its `suggestedFix` beneath it.
