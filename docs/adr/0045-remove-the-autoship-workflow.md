# 45. Remove the autoship workflow

Date: 2026-12-02

## Status

Accepted

Supercedes [41. Autoship's per-round agent dispatch is not ADR 0022's rejected sweep](0041-autoship-step-2b-dispatch-is-not-the-rejected-sweep.md)

## Context

`/autoship` ran bounded rounds of unattended issue delivery: it reclaimed
orphaned `autoship:in-progress` issues, discovered `autoship:ready` issues,
grouped them into batches, and invoked `/ship` for each. It carried its own
skill, a batch-proposer agent, five scripts, a state library, a log appender,
a telemetry stream, and the tests, evals, and registry rows for each.

The maintainer decided the unattended-round model is not worth its upkeep.
Removing it resolves the autoship items of the repo audit (#2421, items 12
and 18, and part of 13).

## Decision

Remove `/autoship` and everything that exists only for it, including
`/ship`'s `--issues` batch mode, the `autoship-batch-proposer` agent, the
`autoship_*.py` scripts and libraries, the `autoship-log.jsonl` telemetry
stream, and their tests and eval fixtures.
[ADR 0041](0041-autoship-step-2b-dispatch-is-not-the-rejected-sweep.md) is
superseded because the dispatch it justified no longer exists.

Keep what other features use: `/ship` (single-issue only),
the workflow-state and iteration-journal streams, the cost meter, and
`DEV_TEAM_AUTO_APPROVE`. Past records stay as history: the changelogs, the
config changelog, and the recorded mutation baseline.

A repo invariant fails if `autoship` reappears outside those files.

## Consequences

- Breaking: `/autoship`, its flags, and the `autoship:*` labels stop working.
- No unattended issue-delivery loop ships; run `/ship` per issue.
- `/ship`'s `--issues` batch mode and the resume guard's batch verdicts are removed with it:
  `/autoship` was their only caller. `ship_resume_guard.py` now takes `--issue <n>`.
