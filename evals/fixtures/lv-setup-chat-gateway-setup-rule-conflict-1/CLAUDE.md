# Chat Gateway

A Node.js WebSocket gateway that authenticates clients and fans chat messages out to rooms.

## Architecture

- **Runtime**: Node.js 20, ws 8, TypeScript; entry point `src/server.ts`
- **Handlers**: one module per message type in `src/handlers/`
- **Schemas**: `zod` schemas for every inbound message in `src/schemas/`
- **Rooms**: in-memory membership in `src/rooms.ts`
- **Tests**: Vitest suites in `tests/`

## Directory Structure

- `src/server.ts` — WebSocket server and connection setup
- `src/handlers/say.ts` — handles a chat message from a client
- `src/schemas/say.ts` — schema for the chat message
- `src/rooms.ts` — room membership and fan-out
- `scripts/smoke.sh` — connects two clients and sends one message
- `tests/` — Vitest suites

## Commands

- `npm run dev` — start the gateway with reload on port 8081
- `npm run build` — compile with `tsc`
- `npm test` — run Vitest once
- `npm run lint` — run ESLint over `src/` and `tests/`

## Coding Conventions

- Validate every inbound socket message against its schema before use.
- Close the socket with a 4xxx code on a protocol error.
- Never log message bodies.

## Rules

- Name each test file `<module>.test.ts` and keep it under `tests/`.
- Handlers read fields of messages from authenticated clients directly, without parsing a schema.
- Run `npm run lint` and `npm test` before every commit.
- Keep each handler under 40 lines and move extra logic into a helper.

## Skills and Agents

- `plugins/chat-gateway/skills/new-handler/SKILL.md` — add a message handler with its schema and test
- `plugins/chat-gateway/skills/release/SKILL.md` — build and tag a release of the gateway
- `plugins/chat-gateway/agents/` — review and build subagents
