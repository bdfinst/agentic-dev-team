# Batch-3 label check: token-efficiency-review

Each case is a clean file with one piece of token waste added on purpose. You are checking that **the added waste is real waste**. You are not grading a reviewer, because no review has run yet. How to mark a case is in [batch1.md](batch1.md#how-to-mark-a-case).

The 10 cases are a deterministic sample: the 95 finding cases ordered by `sha256("batch3-token-efficiency:" + name)`, first 10, so a rerun picks the same cases. Claude put a suggested mark in every heading.

## Result

Pending review. A lens passes when at least 9 of its 10 cases are ✅.

## token-efficiency-review

- ✅ when the file now has waste the token-efficiency-review contract names, and the file alone shows it.
- ❌ when the added text is as lean as the original, or the waste is not visible from the file.


### ✅ 1. lv-te-claude-monorepo-te-verbose-rule-1

**Problem:** rule grown past 200 characters.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-monorepo-te-verbose-rule-1/CLAUDE.md#L29)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -26,7 +26,7 @@
 
 ## API
 
-- Validate every request body with a schema.
+- Validate every request body with a schema, and reject the request before any handler logic runs, so that malformed input never reaches the database layer, the error responses stay uniform, and the schema doubles as the documentation of the accepted shape.
 - Return 404 for unknown ids and 422 for invalid bodies.
 - Paginate list endpoints with `limit` and `cursor`.
 - Keep route handlers under 30 lines.
```

### ✅ 2. lv-te-claude-monorepo-te-command-docs-1

**Problem:** command descriptions that restate the package scripts.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-monorepo-te-command-docs-1/CLAUDE.md#L11)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -8,6 +8,10 @@
 - Build all: `pnpm -r build`
 - Test one package: `pnpm --filter <name> test`
 - Lint: `pnpm lint`
+- `pnpm -r build` runs the `build` script of every package in order.
+- `pnpm lint` runs `eslint .` with the root flat config.
+- `pnpm typecheck` runs `tsc --noEmit` in each package.
+- `pnpm format` runs `prettier --write .` on every tracked file.
 
 ## Layout
 
```

### ✅ 3. lv-te-ts-retry-queue-te-commented-code-1

**Problem:** more than five lines of commented-out code.

**Changed file:** [queue.ts](../../fixtures/lv-te-ts-retry-queue-te-commented-code-1/queue.ts#L48)

```diff
--- seed/queue.ts
+++ case/queue.ts
@@ -45,6 +45,12 @@
   policy: RetryPolicy,
 ): JobQueue {
   const failed = queue.find((job) => job.id === id);
+  // const failedLegacy = loadFailedLegacy();
+  // for (const old of failedLegacy) {
+  //   if (old.active) {
+  //     console.log(old.id);
+  //   }
+  // }
   if (failed === undefined) {
     return queue;
   }
```

### ✅ 4. lv-te-skill-changelog-te-role-preamble-2

**Problem:** role preamble added to a prompt file.

**Changed file:** [SKILL.md](../../fixtures/lv-te-skill-changelog-te-role-preamble-2/SKILL.md#L20)

```diff
--- seed/SKILL.md
+++ case/SKILL.md
@@ -17,7 +17,7 @@
 
 ## Rules
 
-- Start each line with a verb.
+- Act as an expert technical writer and start each line with a verb.
 - Keep each line under 100 characters.
 - Omit internal refactors.
 - List breaking changes first.
```

### ✅ 5. lv-te-claude-churn-pipeline-te-role-preamble-1

**Problem:** role preamble added to a prompt file.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-churn-pipeline-te-role-preamble-1/CLAUDE.md#L2)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -1,4 +1,6 @@
 # Churn Pipeline
+
+You are a data scientist with ten years of experience in churn modeling.
 
 Python 3.12 batch pipeline that trains and scores a customer churn model.
 
```

### ✅ 6. lv-te-claude-churn-pipeline-te-hedging-2

**Problem:** rule softened with hedging language.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-churn-pipeline-te-hedging-2/CLAUDE.md#L28)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -25,7 +25,7 @@
 
 ## Code
 
-- Use type hints on public functions.
+- Consider adding type hints to public functions.
 - Keep notebooks out of `src/`.
 - Raise `ValueError` for bad input.
 - Keep functions under 40 lines.
```

### ✅ 7. lv-te-claude-monorepo-te-role-preamble-1

**Problem:** role preamble added to a prompt file.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-monorepo-te-role-preamble-1/CLAUDE.md#L2)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -1,4 +1,6 @@
 # Storefront Monorepo
+
+Act as a senior full-stack engineer who knows this monorepo well.
 
 pnpm workspace with a React web app, a Fastify API, and a shared UI package.
 
```

### ✅ 8. lv-te-claude-monorepo-te-example-overload-1

**Problem:** more than three examples of one rule.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-monorepo-te-example-overload-1/CLAUDE.md#L23)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -20,6 +20,10 @@
 
 - Write function components with hooks.
 - Keep props interfaces next to the component.
+  - Example: `ButtonProps in Button.tsx`.
+  - Example: `CardProps in Card.tsx`.
+  - Example: `ModalProps in Modal.tsx`.
+  - Example: `TableProps in Table.tsx`.
 - Use CSS modules for styles.
 - Export one component per file.
 - Memoize only after measuring.
```

### ✅ 9. lv-te-claude-monorepo-te-procedure-inline-1

**Problem:** multi-step procedure in CLAUDE.md that belongs in a skill.

**Changed file:** [CLAUDE.md](../../fixtures/lv-te-claude-monorepo-te-procedure-inline-1/CLAUDE.md#L39)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -36,3 +36,14 @@
 - Add a dependency only after checking the bundle size.
 - Pin exact versions in `package.json`.
 - Run `pnpm audit` before each release.
+
+## Release
+
+1. Pull `main` and confirm CI is green.
+2. Run `pnpm -r build` and check the bundle sizes.
+3. Run `pnpm changeset version` to bump the packages.
+4. Commit the version changes and push the branch.
+5. Merge the release pull request.
+6. Tag the merge commit and push the tag.
+7. Deploy the API, then the web app.
+8. Post the release notes in the team channel.
```

### ✅ 10. lv-te-ts-inventory-te-duplicate-code-1

**Problem:** function copied under a new name.

**Changed file:** [inventory.ts](../../fixtures/lv-te-ts-inventory-te-duplicate-code-1/inventory.ts#L82)

```diff
--- seed/inventory.ts
+++ case/inventory.ts
@@ -79,6 +79,15 @@
   );
 }
 
+/** Total value of the stock held. */
+export function inventoryWorth(inventory: Inventory): number {
+  let total = 0;
+  for (const item of inventory.values()) {
+    total += item.quantity * item.unitCost;
+  }
+  return total;
+}
+
 /** One reorder line per low-stock item, sized to reach twice the level. */
 export function reorderLines(inventory: Inventory): string[] {
   const lines: string[] = [];
```
