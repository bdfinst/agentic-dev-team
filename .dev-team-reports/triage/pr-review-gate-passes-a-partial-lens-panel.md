---
id: pr-review-gate-passes-a-partial-lens-panel
created: 2026-12-08T00:00:00Z
status: resolved
confidence: confirmed
issue: 2477
---

# PR review gate passes a partial lens panel and is written by the model it gates

## Problem

- **Actual behavior**: The pre-PR gate opens `gh pr create` when the gate file's hash matches the branch diff and the dispatch ledger holds at least one distinct registered review-agent dispatch. A diff whose computed lens roster has 12 lenses passes with 1 lens dispatched. The gate file itself is written by the orchestrating model, following prose in `/code-review` step 9 that the model evaluates.
- **Expected behavior**: The gate refuses unless every lens the roster resolver computes for the branch diff was dispatched for that diff's content. A script, not the model, decides whether to write the gate file, from ledger evidence.
- **Reproduction**: `python3 -m pytest -q plugins/dev-team/tests/hooks/test_pre_pr_review.py -k one_distinct_dispatch_is_sufficient` passes (gate exit 0) while `python3 plugins/dev-team/scripts/select_lenses.py --files a.ts --added a.ts` returns 12 lenses for that fixture's diff.

## Root Cause Analysis

The PR-time gate hook's terminal check counts distinct dispatched agents against a floor of 1. It never computes the roster the lens resolver returns for the branch diff, so it cannot tell a full panel from a partial one. The roster the orchestrator dispatches is its own choice, and nothing records a skipped lens.

The gate file is written by a shell snippet in `/code-review` step 9. The conditions for that write (overall pass/warn, no fix-loop escalation, no dispatch failure) are prose the orchestrating model evaluates. Only the dispatch-failure condition has a mechanical backstop in the hook. The model that ran the review therefore certifies its own review.

Evidence: the reproduction test above passes with one dispatch against a 12-lens roster.

## TDD Fix Plan

1. **RED**: Write a gate-hook test where the branch diff's computed roster has several lenses, the gate file hash matches, and the ledger holds dispatches for all but one roster lens; expect exit 2 and a message naming the missing lens. Also update the existing one-dispatch/two-dispatch passing tests so they dispatch the full computed roster.
   **GREEN**: In the gate hook, compute the roster for the branch diff with the lens resolver (changed files plus added files from the branch diff), and add a roster-coverage verdict after the dispatch-failure veto: block when any roster lens is absent from the in-window dispatched agents for the current hash; block (fail closed) when the resolver reports an unreadable-registry or unreadable-file warning. Keep the doc-only and single-agent exemption events ahead of it.

2. **RED**: Write tests for a gate-writer script: it writes the current branch-diff hash to the gate file when the same evidence the hook checks (hash, roster coverage, no dispatch failure) passes and the caller reports overall pass/warn with no escalation; it refuses (non-zero exit, no file written) when any roster lens is missing from the ledger, when a dispatch failure is on record, or when overall is fail or escalated.
   **GREEN**: Add the writer script under the code-review skill's scripts, sharing the hook's evidence evaluation. Replace the hand-write snippet in `/code-review` step 9 (and the doc-only branch) with a call to the script, and document there which conditions the script computes and which the review output supplies.

**REFACTOR**: Remove or reword the `_MIN_DISTINCT_DISPATCHES` floor prose that no longer describes the terminal check.

## Acceptance Criteria

- [ ] Root cause is addressed (not just symptom)
- [ ] All new tests pass
- [ ] Existing tests still pass
- [ ] No regressions introduced

## Resolution

The PR gate now recomputes the lens roster a branch diff requires and blocks unless every lens in it has a recent dispatch for that content. The roster comes from one function, `required_roster.py`: the lens resolver narrowed by `/code-review` step 3's change-shape, change-size and diff-signal gates. Step 3 dispatches that roster, and the PR hook, the lane integrate check and the new gate writer all recompute it, so the panel a review runs and the panel the gate checks cannot drift. A roster that cannot be computed blocks. A single-agent `--agent` review no longer opens the gate.

The model no longer writes `.pr-review-passed`. `write_pr_review_gate.py` writes it only when the review's `--overall` is not `fail`, `--escalated` is unset, and the PR hook's own ledger check passes. On a refusal it removes any earlier gate file. Step 9 of `/code-review` has a table of who decides each condition.

Cycle 3 was added during the run: cycle 1's resolver-only roster blocked valid reviews that step 3 had narrowed.

Not covered: the gate does not yet require the manifest-governed reactivity lenses or the SQL detector's `sql-review`, which step 3 adds on top of the roster. The auto-scope closing pass still composes to a floor of 1 and does not open the gate; a `--since <base>` review (`/pr`'s path) does.

Files touched: `hooks/pre_pr_review.py`, `hooks/lib/review_roster_coverage.py`, `hooks/lib/name_status.py`, `scripts/select_lenses.py`, `scripts/lane.py`, `skills/code-review/scripts/{required_roster,write_pr_review_gate,changed_file_list}.py`, `skills/code-review/SKILL.md`, `docs/code-review-process.md`, plus tests and fixtures.
