---
name: new-endpoint
description: Add an API route with input validation and a test. Use when asked for a new endpoint.
user-invocable: true
---

# New Endpoint

1. Copy `app/api/holds/route.ts` as the starting point.
2. Define the request schema with `zod` before reading the body.
3. Add a test in `tests/` for the schema.
4. Run `npm test` and confirm it passes.
