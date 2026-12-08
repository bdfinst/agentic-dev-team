# 47. Add a web-prototype skill that bypasses the delivery pipeline

Date: 2026-12-06

## Status

Accepted

## Context

The delivery pipeline (`/specs`, `/plan`, `/build`) assumes the team already knows what to build. Web UI ideas often start earlier, so teams prototype outside the plugin or pay for tests, plans, and reviews on code they will discard.

## Decision

Add a user-invocable `/web-prototype` skill. It runs a fast, test-free loop for a web UI idea. Its `graduate` mode hands the result to `/specs` as one handoff document and one epic issue per feature.

- Prototypes live on `proto/<name>` branches. On a `proto/*` branch the orchestrator routes code changes to the prototype loop and never runs the Task Size Gate.
- Prototype code is never merged. Only the handoff documents carry forward. A push guard hook blocks any `git push` that could create or update a `proto/*` ref on a remote.
- Each prototype runs in its own git worktree, a sibling directory of the main checkout. The developer keeps working in the main checkout at the same time, and the skill never changes the main checkout's working tree or branch.

The limits of v1:

- v1 is POSIX only (macOS and Linux). On Windows the scripts stop with a "not supported yet" message. This is a deliberate, temporary exception to the cross-OS rule in [ADR 0014](0014-python-for-cross-os-scripts.md) and [ADR 0015](0015-bash-removal-complete.md).
- The push guard is best effort. It blocks what the shared Bash segment parser can read and blocks when it cannot tell. It does not stop a push from outside Claude Code.
- The scope thresholds that trigger the split warning (more than 3 routes, more than 2 clusters, or more than 2 isolated entities) are uncalibrated. They are a starting guess to tune from use.

## Consequences

- A prototype costs no test, plan, or review effort. This is outside the single build cadence of [ADR 0017](0017-single-build-cadence-remove-classic-tdd-opt-in.md), which governs code that can merge. Prototype code never merges. v1 has no discard command. A contributor discards a prototype by stopping it and removing its worktree with `/web-prototype stop`, which keeps the branch, and then deleting the `proto/<name>` branch.
- The [orchestrator](../../plugins/dev-team/agents/orchestrator.md) carries one more routing rule. The rule delegates to the skill.
- Skipping the Task Size Gate on `proto/*` branches is safe only because prototype code never merges. Merging a `proto/*` branch defeats the design.
- A developer who pushes outside Claude Code can still publish a `proto/*` branch. Reviewers must refuse to merge one.
- The thresholds might warn too early or too late until someone calibrates them.
