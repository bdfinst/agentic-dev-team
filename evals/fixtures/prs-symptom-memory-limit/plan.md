# Plan: Stop the nightly import from running out of memory

**Created**: 2026-11-28
**Branch**: fix/import-oom
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

The nightly partner-catalog import was killed for running out of memory on 9
of the last 30 nights, and each failed night leaves partner prices up to a day
stale; 6 partners have complained. The job holds the whole partner file in
memory, and the files grow by about 8% a month. The job now uses 1.9 GB of its
2 GB limit on a typical night. Raise the job's memory limit from 2 GB to 4 GB.

Alternative considered: a larger worker pool. Rejected because the failures
come from one job's peak memory, not from queue depth.

## Acceptance Criteria

- [ ] AC1: The import job's memory limit is 4 GB in the production deployment configuration.
- [ ] AC2: A night's import of a 1.9 GB partner file completes and records `succeeded` in the import log.
- [ ] AC3: The job logs its peak memory use at the end of each run.

## Out of scope

- Changing the partner file format.
- Changing the import schedule.

## Slices

### Slice 1: Raise the limit and log peak memory

**Depends-on:** none
**Files:** `deploy/import-job.yaml`, `jobs/import_catalog.py`, `tests/jobs/test_import_catalog.py`

**Behavior:**

```gherkin
Feature: Nightly import memory headroom

  Scenario: Large file imports within the new limit
    # Still passes if: the import log line is reworded
    Given a partner file of 1.9 GB
    When the nightly import runs with the production configuration
    Then the import log records "succeeded"

  Scenario: Peak memory is logged
    # Still passes if: the memory figure is printed in MB instead of GB
    Given a partner file of 100 MB
    When the nightly import finishes
    Then the job log holds one line with the peak memory use
```

**Steps:**

#### Step 1.1: Raise the limit

**Complexity**: trivial
**IMPLEMENT**: Set the `memory` limit in `deploy/import-job.yaml` from `2Gi` to `4Gi`
**TEST**: Config test asserts the production limit is `4Gi`
**REFACTOR**: None
**Files**: `deploy/import-job.yaml`
**Covers**: AC1
**Commit**: `fix(deploy): raise the import job memory limit to 4 GB`

#### Step 1.2: Log peak memory

**Complexity**: standard
**IMPLEMENT**: At the end of `run_import`, log the process's peak resident memory
**TEST**: Run the import on a 100 MB file and assert one log line with a peak figure; run a 1.9 GB file in the staging job and assert `succeeded`
**REFACTOR**: Extract `log_peak_memory()`
**Files**: `jobs/import_catalog.py`, `tests/jobs/test_import_catalog.py`
**Covers**: AC2, AC3
**Commit**: `feat(jobs): log peak memory of the nightly import`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Rollout and rollback

Apply the new limit in the next deploy. Rollback is reverting the limit to
`2Gi`; no data or schema change ships.

## Risks & Open Questions

- The 4 GB limit is reached at about 100 more days of file growth; the job's log will show the trend.
