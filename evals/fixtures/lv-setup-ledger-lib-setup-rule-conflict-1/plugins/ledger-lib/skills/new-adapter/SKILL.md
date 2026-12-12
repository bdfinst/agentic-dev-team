---
name: new-adapter
description: Add a format adapter with its test. Use when asked to support a new file format.
user-invocable: true
---

# New Adapter

1. Copy `src/adapters/csv.ts` as the starting point.
2. Convert every amount with `toMinor` from `src/core/money.ts`.
3. Add a test in `tests/` for a balanced and an unbalanced file.
4. Run `npm test` and confirm it passes.
