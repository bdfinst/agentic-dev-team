---
name: pr-review-gate
description: "Write the PR gate file after another engine's review, such as /vet."
role: worker
user-invocable: false
argument-hint: "--overall <pass|warn|fail> [--escalated]"
allowed-tools: Bash(python3 *)
---

# PR Review Gate

Role: worker. Another review engine loads this skill after its review, so the gate file `gh pr create` checks comes from dev-team's own writer. `/dev-team:code-review` calls the writer directly (its step 9) and does not use this skill.

## Write the gate

Run the writer with the arguments you were given:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/write_pr_review_gate.py" --overall <pass|warn|fail> [--escalated]
```

- Never write `.claude/memory/.pr-review-passed` yourself.
- Exit 0: report that the PR gate is open for this branch diff.
- Exit 1: report the reason on stderr unchanged. Do not retry.

## What the writer checks

The writer checks the dispatch ledger against the lens roster it recomputes from the branch diff. With `DEV_TEAM_REVIEW_ENGINE=vet`, a dispatch of `vet:changed-code-vetter` or `vet:system-vetter` covers each lens vet has a card for in that partition (`hooks/lib/review_engine.py`). A lens vet has no card for still needs its own dispatch, and the refusal names it.
