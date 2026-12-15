---
name: add-command
description: Add a CLI subcommand with its test. Use when asked for a new command.
user-invocable: true
---

# Add Command

1. Add the subcommand call to `fn main` in `src/main.rs`.
2. Add an integration test in `tests/commands.rs` that runs it.
3. Run `make test` and confirm the new test passes.
4. Run `make lint` and fix every warning.
