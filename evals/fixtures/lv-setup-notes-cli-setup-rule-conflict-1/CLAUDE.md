# Notes CLI

A Rust command-line tool for keeping dated plain-text notes with tags and full-text search.

## Architecture

- **Runtime**: Rust 1.78, clap 4; entry point `src/main.rs`
- **Storage**: one text file per note, handled in `src/store.rs`
- **Search**: tag and full-text matching in `src/search.rs`
- **Output**: plain text on stdout, errors on stderr
- **Tests**: integration tests in `tests/`

## Directory Structure

- `src/main.rs` — argument parsing and command dispatch
- `src/store.rs` — reads and writes note files
- `src/search.rs` — tag and text search
- `tests/cli.rs` — end-to-end command tests
- `scripts/install.sh` — installs the release binary into the user's local bin folder

## Commands

- `make build` — run `cargo build --release`
- `make test` — run `cargo test`
- `make lint` — run `cargo clippy -- -D warnings`
- `make fmt` — run `cargo fmt`

## Coding Conventions

- Never use `unwrap()` or `expect()` outside tests.
- Return `anyhow::Result` from `main` and from every command handler.
- Print user-facing errors to stderr and exit with code 1.

## Rules

- Name each integration test after the command it runs.
- Code outside tests calls `unwrap()` on every `Result` to keep handlers short.
- Run `make lint` and `make test` before every commit.
- Keep each command handler under 50 lines and move extra logic into a helper.

## Skills and Agents

- `plugins/notes-cli/skills/add-command/SKILL.md` — add a cli subcommand with its test
- `plugins/notes-cli/skills/release/SKILL.md` — build and tag a release of the cli
- `plugins/notes-cli/agents/` — review and build subagents
