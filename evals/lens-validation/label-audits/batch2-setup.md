# Batch-2 label check: claude-setup-review

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet. How to mark a case is in [batch1.md](batch1.md#how-to-mark-a-case).

The 10 cases are a deterministic sample: the 95 finding cases sorted by name, then every 9th from the 5th. Claude put a suggested mark in every heading.

## Result

Pending review. A lens passes when at least 9 of its 10 cases are ✅.

## claude-setup-review

- ✅ when the Claude Code setup now breaks a rule the claude-setup-review contract names (an agent frontmatter field the schema rejects, a path or command the project does not hold, a missing CLAUDE.md section, a conflicting or vague rule), and the files alone show it.
- ❌ when Claude Code and a reader of the setup are not affected, or nothing in the files shows the setup is wrong.

### ✅ 1. lv-setup-booking-portal-setup-agent-unsupported-field-1

**Problem:** Plugin agent with a field that is ignored for plugin agents at plugins/booking-portal/agents/api-writer.md line 8.

**Changed file:** [plugins/booking-portal/agents/api-writer.md](../../fixtures/lv-setup-booking-portal-setup-agent-unsupported-field-1/plugins/booking-portal/agents/api-writer.md#L8)

```diff
--- seed/plugins/booking-portal/agents/api-writer.md
+++ case/plugins/booking-portal/agents/api-writer.md
@@ -5,6 +5,7 @@
 model: sonnet
 effort: medium
 color: blue
+permissionMode: acceptEdits
 memory: project
 maxTurns: 20
 ---
```

### ✅ 2. lv-setup-chat-gateway-setup-agent-maxturns-invalid-1

**Problem:** Agent maxTurns that is not a positive integer at plugins/chat-gateway/agents/handler-writer.md line 9.

**Changed file:** [plugins/chat-gateway/agents/handler-writer.md](../../fixtures/lv-setup-chat-gateway-setup-agent-maxturns-invalid-1/plugins/chat-gateway/agents/handler-writer.md#L9)

```diff
--- seed/plugins/chat-gateway/agents/handler-writer.md
+++ case/plugins/chat-gateway/agents/handler-writer.md
@@ -6,7 +6,7 @@
 effort: medium
 color: blue
 memory: project
-maxTurns: 20
+maxTurns: 2.5
 ---
 
 Add one handler under `src/handlers/`, one schema under `src/schemas/` and one test under `tests/`.
```

### ✅ 3. lv-setup-chat-gateway-setup-skill-command-wrong-1

**Problem:** Skill step runs a command the manifest does not define at plugins/chat-gateway/skills/release/SKILL.md line 9.

**Changed file:** [plugins/chat-gateway/skills/release/SKILL.md](../../fixtures/lv-setup-chat-gateway-setup-skill-command-wrong-1/plugins/chat-gateway/skills/release/SKILL.md#L9)

```diff
--- seed/plugins/chat-gateway/skills/release/SKILL.md
+++ case/plugins/chat-gateway/skills/release/SKILL.md
@@ -6,7 +6,7 @@
 
 # Release
 
-1. Run `npm run lint` and stop on any error.
+1. Run `npm run lint:all` and stop on any error.
 2. Run `npm run build` and stop on any error.
 3. Run `scripts/smoke.sh` against the built server.
 4. Create the version tag with `git tag` and push it.
```

### ✅ 4. lv-setup-churn-pipeline-setup-rule-conflict-1

**Problem:** Two rules in CLAUDE.md that contradict each other at CLAUDE.md line 38.

**Changed file:** [CLAUDE.md](../../fixtures/lv-setup-churn-pipeline-setup-rule-conflict-1/CLAUDE.md#L38)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -35,7 +35,7 @@
 ## Rules
 
 - Name each test file `test_<module>.py` and keep it under `tests/`.
-- Every step takes its random seed from `config/pipeline.yaml`.
+- Every step leaves its random seed unset so each run uses a different split.
 - Run `make lint` and `make test` before every commit.
 - Keep each step module under 120 lines and split it when it grows past that.
 
```

### ✅ 5. lv-setup-fleet-telemetry-setup-agent-name-invalid-1

**Problem:** Agent name that is not lowercase letters, digits and hyphens starting with a letter at plugins/fleet-telemetry/agents/load-runner.md line 2.

**Changed file:** [plugins/fleet-telemetry/agents/load-runner.md](../../fixtures/lv-setup-fleet-telemetry-setup-agent-name-invalid-1/plugins/fleet-telemetry/agents/load-runner.md#L2)

```diff
--- seed/plugins/fleet-telemetry/agents/load-runner.md
+++ case/plugins/fleet-telemetry/agents/load-runner.md
@@ -1,5 +1,5 @@
 ---
-name: load-runner
+name: LOAD-RUNNER
 description: Run the ingest server against recorded telemetry in an isolated worktree and summarize drops.
 tools: Read, Grep, Glob, Bash
 model: inherit
```

### ✅ 6. lv-setup-invoice-service-setup-agent-effort-invalid-1

**Problem:** Agent effort outside low, medium, high, xhigh and max at plugins/invoice-service/agents/statement-runner.md line 6.

**Changed file:** [plugins/invoice-service/agents/statement-runner.md](../../fixtures/lv-setup-invoice-service-setup-agent-effort-invalid-1/plugins/invoice-service/agents/statement-runner.md#L6)

```diff
--- seed/plugins/invoice-service/agents/statement-runner.md
+++ case/plugins/invoice-service/agents/statement-runner.md
@@ -3,7 +3,7 @@
 description: Run the nightly statement export in an isolated worktree and summarize any failures.
 tools: Read, Grep, Glob, Bash
 model: inherit
-effort: low
+effort: normal
 color: purple
 background: false
 isolation: worktree
```

### ✅ 7. lv-setup-invoice-service-setup-skill-command-wrong-1

**Problem:** Skill step runs a command the manifest does not define at plugins/invoice-service/skills/tax-rule/SKILL.md line 12.

**Changed file:** [plugins/invoice-service/skills/tax-rule/SKILL.md](../../fixtures/lv-setup-invoice-service-setup-skill-command-wrong-1/plugins/invoice-service/skills/tax-rule/SKILL.md#L12)

```diff
--- seed/plugins/invoice-service/skills/tax-rule/SKILL.md
+++ case/plugins/invoice-service/skills/tax-rule/SKILL.md
@@ -9,4 +9,4 @@
 1. Copy `app/tax/eu.py` as the template for the new region.
 2. Add the rates as `Decimal` values in the new module.
 3. Add a test in `tests/` named `test_tax_<region>.py`.
-4. Run `make lint` and fix every finding.
+4. Run `make lint-all` and fix every finding.
```

### ✅ 8. lv-setup-ledger-lib-setup-rule-conflict-1

**Problem:** Two rules in CLAUDE.md that contradict each other at CLAUDE.md line 37.

**Changed file:** [CLAUDE.md](../../fixtures/lv-setup-ledger-lib-setup-rule-conflict-1/CLAUDE.md#L37)

```diff
--- seed/CLAUDE.md
+++ case/CLAUDE.md
@@ -34,7 +34,7 @@
 ## Rules
 
 - Name each test file `<module>.test.ts` and keep it under `tests/`.
-- Functions in `src/core/` take the posting date as a parameter instead of reading the clock.
+- Functions in `src/core/` read the posting date from the system clock when none is given.
 - Run `npm run lint` and `npm test` before every commit.
 - Keep each module under 200 lines and split it when it grows past that.
 
```

### ✅ 9. lv-setup-notes-cli-setup-agent-name-invalid-1

**Problem:** Agent name that is not lowercase letters, digits and hyphens starting with a letter at plugins/notes-cli/agents/error-handling-auditor.md line 2.

**Changed file:** [plugins/notes-cli/agents/error-handling-auditor.md](../../fixtures/lv-setup-notes-cli-setup-agent-name-invalid-1/plugins/notes-cli/agents/error-handling-auditor.md#L2)

```diff
--- seed/plugins/notes-cli/agents/error-handling-auditor.md
+++ case/plugins/notes-cli/agents/error-handling-auditor.md
@@ -1,5 +1,5 @@
 ---
-name: error-handling-auditor
+name: 9-error-handling-auditor
 description: Check Rust code for unwrap and expect calls and weak error handling and report each with file and line.
 tools: Read, Grep, Glob
 model: haiku
```

### ✅ 10. lv-setup-recipe-box-setup-agent-effort-invalid-1

**Problem:** Agent effort outside low, medium, high, xhigh and max at plugins/recipe-box/agents/component-reviewer.md line 6.

**Changed file:** [plugins/recipe-box/agents/component-reviewer.md](../../fixtures/lv-setup-recipe-box-setup-agent-effort-invalid-1/plugins/recipe-box/agents/component-reviewer.md#L6)

```diff
--- seed/plugins/recipe-box/agents/component-reviewer.md
+++ case/plugins/recipe-box/agents/component-reviewer.md
@@ -3,7 +3,7 @@
 description: Review React components for prop typing, export style and file size and report each with file and line.
 tools: Read, Grep, Glob
 model: haiku
-effort: high
+effort: extreme
 color: green
 ---
 
```
