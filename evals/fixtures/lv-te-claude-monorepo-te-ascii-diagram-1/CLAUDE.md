# Storefront Monorepo

pnpm workspace with a React web app, a Fastify API, and a shared UI package.

```text
+----------+     +-----------+     +-----------+
| Web app  | --> | Fastify   | --> | Postgres  |
+----------+     +-----------+     +-----------+
                       |
                       v
                 +-----------+
                 | Shared UI |
                 +-----------+
```

## Commands

- Install: `pnpm install --frozen-lockfile`
- Build all: `pnpm -r build`
- Test one package: `pnpm --filter <name> test`
- Lint: `pnpm lint`

## Layout

- Put shared components in `packages/ui`.
- Put API routes in `apps/api/src/routes`.
- Put page components in `apps/web/src/pages`.
- Import across packages through the package name only.

## Components

- Write function components with hooks.
- Keep props interfaces next to the component.
- Use CSS modules for styles.
- Export one component per file.
- Memoize only after measuring.

## API

- Validate every request body with a schema.
- Return 404 for unknown ids and 422 for invalid bodies.
- Paginate list endpoints with `limit` and `cursor`.
- Keep route handlers under 30 lines.

## Dependencies

- Add a dependency only after checking the bundle size.
- Pin exact versions in `package.json`.
- Run `pnpm audit` before each release.
