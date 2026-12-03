---
name: review
description: "Alias for /code-review. Use when: \"review my code\", \"check this before I PR\", \"what's wrong with this\", \"run the agents\"."
argument-hint: >-
  [--agent <name>] [--since <ref>] [--path <dir>] [--all] [--json]
  [--internal] [--force --reason "<text>"]
  [--static-analysis|--no-static-analysis] [--init-risks] [--background]
user-invocable: true
allowed-tools: >-
  Read, Write, Edit, Grep, Glob, AskUserQuestion, Agent,
  Bash(git diff *), Bash(npx *), Bash(npm run *),
  Bash(pnpm *), Bash(yarn *), Bash(tsc *), Bash(eslint *),
  Bash(git log *), Bash(gh run *), Bash(semgrep *),
  Bash(ruff *), Bash(mypy *), Skill(review-agent *)
disable-model-invocation: true
---

# Review (alias)

Role: orchestrator.

## Orchestrator constraints

1. Pure alias — change no behavior.
2. Pass all arguments through to /code-review unchanged.
3. **Be concise.** Defer all output to code-review.md.

This is an alias for `/code-review`. Read and follow
`skills/code-review/SKILL.md` with all arguments passed through.

> **Keep frontmatter in sync.** This alias delegates the entire `/code-review`
> flow, so its `allowed-tools` and `argument-hint` MUST mirror
> `skills/code-review/SKILL.md`. `allowed-tools` is an allowlist — omitting a tool
> the canonical command needs (e.g. `Edit` for the fix loop, `AskUserQuestion`
> for the fix/report prompt, `Bash(ruff *)` for Python lint) silently breaks
> that capability under `/review`.

Arguments: $ARGUMENTS

## Steps

### 1. Pass through

Read and follow `skills/code-review/SKILL.md` with `$ARGUMENTS` unchanged.
