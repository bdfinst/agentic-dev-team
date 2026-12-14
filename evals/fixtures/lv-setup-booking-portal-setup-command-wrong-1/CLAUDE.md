# Booking Portal

A Next.js app where guests search rooms, hold a booking and pay a deposit.

## Architecture

- **Runtime**: Node.js 20, Next.js 14 app router, TypeScript; root layout `app/layout.tsx`
- **Pages**: server components in `app/rooms/`
- **API**: route handlers in `app/api/`
- **Payments**: the payment provider adapter in `lib/payments.ts`
- **Tests**: Vitest suites in `tests/`

## Directory Structure

- `app/layout.tsx` — root layout and fonts
- `app/rooms/page.tsx` — room search page
- `app/api/holds/route.ts` — creates a temporary booking hold
- `lib/payments.ts` — deposit charge through the payment provider
- `lib/config.ts` — the only reader of environment variables
- `tests/` — Vitest suites

## Commands

- `npm run dev:all` — start the Next.js dev server on port 3000
- `npm run build` — build for production
- `npm test` — run Vitest once
- `npm run lint` — run `next lint`

## Coding Conventions

- Fetch page data in server components; do not fetch it in the browser.
- Read environment variables only in `lib/config.ts`.
- Validate route input with `zod` before use.

## Rules

- Name each test file `<module>.test.ts` and keep it under `tests/`.
- Page data comes from server components, never from `useEffect` in the browser.
- Run `npm run lint` and `npm test` before every commit.
- Keep each route handler under 40 lines and move extra logic into `lib/`.

## Skills and Agents

- `plugins/booking-portal/skills/new-endpoint/SKILL.md` — add an api route with input validation and a test
- `plugins/booking-portal/skills/release/SKILL.md` — build and tag a release of the portal
- `plugins/booking-portal/agents/` — review and build subagents
