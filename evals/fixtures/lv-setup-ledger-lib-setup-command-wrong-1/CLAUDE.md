# Ledger Library

A TypeScript library that models double-entry ledgers and posts balanced journal entries.

## Architecture

- **Runtime**: Node.js 20, TypeScript 5; public entry point `src/index.ts`
- **Core**: pure ledger logic in `src/core/`
- **Adapters**: import and export formats in `src/adapters/`
- **Money**: amounts are integer minor units
- **Tests**: Vitest suites in `tests/`

## Directory Structure

- `src/index.ts` — the public API
- `src/core/journal.ts` — balanced journal entry posting
- `src/core/money.ts` — integer minor-unit helpers
- `src/adapters/csv.ts` — CSV import and export
- `tests/` — Vitest suites

## Commands

- `npm run build` — compile with `tsc`
- `npm run test:ci` — run Vitest once
- `npm run lint` — run ESLint over `src/` and `tests/`
- `npm run docs` — generate the API reference with TypeDoc

## Coding Conventions

- Keep `src/core/` pure: no I/O, no clock and no randomness.
- Export the public API only from `src/index.ts`.
- Represent amounts as integer minor units, never floating point.

## Rules

- Name each test file `<module>.test.ts` and keep it under `tests/`.
- Functions in `src/core/` take the posting date as a parameter instead of reading the clock.
- Run `npm run lint` and `npm test` before every commit.
- Keep each module under 200 lines and split it when it grows past that.

## Skills and Agents

- `plugins/ledger-lib/skills/new-adapter/SKILL.md` — add a format adapter with its test
- `plugins/ledger-lib/skills/release/SKILL.md` — build, document and tag a release of the library
- `plugins/ledger-lib/agents/` — review and build subagents
