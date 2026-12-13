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

- Map domain errors to HTTP status in `src/http/errors.ts`.
- Log the request id with every error.
- Return `problem+json` bodies.

## Review

- Open one pull request per change.
- Keep pull requests under 400 changed lines.
- Link the issue in the description.

## Release

1. Pull `main` and confirm CI is green.
2. Run `npm version` with the bump type.
3. Push the tag and wait for the publish job.
4. Open the GitHub release and paste the changelog entry.
5. Deploy the tag to staging.
6. Run the smoke tests against staging.
7. Promote the tag to production.
8. Post the release link in the team channel.
