---
name: new-handler
description: Add a message handler with its schema and test. Use when asked for a new message type.
user-invocable: true
---

# New Handler

1. Copy `src/handlers/chat.ts` as the starting point.
2. Define the message schema in `src/schemas/` before writing the handler.
3. Add a test in `tests/` for the schema.
4. Run `npm test` and confirm it passes.
