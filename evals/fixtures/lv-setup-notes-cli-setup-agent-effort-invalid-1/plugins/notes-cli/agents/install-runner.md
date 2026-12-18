---
name: install-runner
description: Build the release binary and run the install script in an isolated worktree.
tools: Read, Grep, Glob, Bash
model: inherit
effort: fast
color: purple
background: false
isolation: worktree
---

Run `make build` and then `scripts/install.sh` and report any error.

Do not edit source files; report only what the command prints.
