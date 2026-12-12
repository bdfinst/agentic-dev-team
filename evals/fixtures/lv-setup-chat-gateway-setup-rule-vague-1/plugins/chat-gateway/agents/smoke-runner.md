---
name: smoke-runner
description: Start the gateway and run the smoke script in an isolated worktree and summarize failures.
tools: Read, Grep, Glob, Bash
model: inherit
effort: low
color: purple
background: false
isolation: worktree
---

Run `npm run dev` and then `scripts/smoke.sh` and report any dropped message.

Do not edit source files; report only what the command prints.
