# Orders API

Node 22 service that accepts orders and publishes them to the billing queue.

## Commands

- Install: `npm ci`
- Test: `npm test`
- Lint: `npm run lint`
- Start: `npm start`

## Code style

- Use TypeScript strict mode.
- Use named exports.
- Return `Result` values from domain functions. Throw only at the HTTP edge.
- Name handlers `<verb><Noun>Handler`.
- Keep functions under 40 lines.

## Testing

- Write one failing test before each behavior change.
- Mock only the queue client and the clock.
- Name tests for the behavior they prove.
- Run `npm test` before every commit.

## Errors

Errors in a distributed service come in many forms, and callers need a consistent way to tell them apart. A shared convention also keeps reviews short, because nobody has to relearn the local habits. With that background in mind, the rules below apply.

- Map domain errors to HTTP status in `src/http/errors.ts`.
- Log the request id with every error.
- Return `problem+json` bodies.

## Review

- Open one pull request per change.
- Keep pull requests under 400 changed lines.
- Link the issue in the description.
