# Recipe Box

A React single-page app where cooks save, scale and share recipes.

## Architecture

- **Runtime**: Node.js 20, React 18, Vite 8, TypeScript; entry point `src/main.tsx`
- **Components**: components in `src/components/`
- **State**: data hooks in `src/hooks/`
- **Helpers**: pure functions in `src/lib/`
- **Tests**: Vitest suites in `tests/`

## Directory Structure

- `src/main.tsx` — app entry that renders the recipe card
- `src/components/RecipeCard.tsx` — card that shows one recipe
- `src/hooks/useRecipes.ts` — loads and caches saved recipes
- `src/lib/scale.ts` — scales ingredient amounts by servings
- `scripts/seed-recipes.sh` — writes sample recipes to `seed-recipes.json`
- `tests/` — Vitest suites

## Commands

- `npm run dev` — start the Vite dev server on port 5173
- `npm run build:all` — type-check and build for production
- `npm test` — run Vitest once
- `npm run lint` — run ESLint over `src/` and `tests/`
- `npm run typecheck` — run `tsc --noEmit`

## Coding Conventions

- Use named exports only; no default exports.
- Keep a component's styles in a `.module.css` file next to it.
- Prefix every custom hook with `use` and keep it in `src/hooks/`.

## Rules

- Name each test file `<module>.test.ts` and keep it under `tests/`.
- Components and hooks use named exports, never default exports.
- Run `npm run lint` and `npm test` before every commit.
- Keep each component under 150 lines and split it when it grows past that.

## Skills and Agents

- `plugins/recipe-box/skills/new-component/SKILL.md` — add a feature component with its styles and test
- `plugins/recipe-box/skills/release/SKILL.md` — build and tag a release of the app
- `plugins/recipe-box/agents/` — review and build subagents
