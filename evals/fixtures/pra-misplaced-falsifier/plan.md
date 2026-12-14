# Plan: Expiring download links for report exports

**Created**: 2026-11-17
**Branch**: feat/export-link-expiry
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Report export links never expire, so a link pasted into a chat thread keeps
working for anyone who finds it. Make each export link stop working 24 hours
after it is created.

## Acceptance Criteria

- [ ] AC1: A request for an export link less than 24 hours (86,400 seconds) after its creation returns the file (HTTP 200).
- [ ] AC2: A request for an export link 24 hours or more after its creation returns HTTP 410 with error code `LINK_EXPIRED` and no file bytes.
- [ ] AC3: A request for a link token that was never issued returns HTTP 404 with error code `LINK_UNKNOWN`, not `LINK_EXPIRED`.
- [ ] AC4: Creating a new link for the same export does not extend or revive an older link; each link expires 24 hours after its own creation.

## Slices

### Slice 1: Link expiry check

**Depends-on:** none
**Files:** `exports/links.py`, `exports/download.py`, `tests/exports/test_link_expiry.py`

**Behavior:**

```gherkin
Feature: Export link expiry

  Scenario: Fresh link downloads
    # Still passes if: the file is served with a different content-disposition filename
    Given an export link created 23 hours and 59 minutes ago
    When the link is requested
    Then the response status is 200
    And the file bytes are returned

  Scenario: Expired link is refused
    Given an export link created exactly 24 hours ago
    # Still passes if: the 410 body also names the export
    When the link is requested
    Then the response status is 410
    And the error code is "LINK_EXPIRED"
    And no file bytes are returned

  Scenario: Unknown token
    # Still passes if: unknown tokens are also written to the access log
    Given no link with token "zz-unknown" was ever issued
    When the link "zz-unknown" is requested
    Then the response status is 404
    And the error code is "LINK_UNKNOWN"

  Scenario: A newer link does not revive an older one
    # Still passes if: the newer link is also refused after 24 hours
    Given export "Q3 sales" has link "L1" created 25 hours ago
    And a new link "L2" for "Q3 sales" is created now
    When "L1" is requested
    Then the response status is 410
    And "L2" still returns the file
```

**Steps:**

#### Step 1.1: Expiry rule

**Complexity**: standard
**IMPLEMENT**: Add `is_expired(created_at, now)` in `exports/links.py`, true when `now - created_at >= 86400` seconds
**TEST**: Table test with ages 86399, 86400 and 86401 seconds; assert false, true, true. Use an injected clock, not the system clock
**REFACTOR**: Name the 86400 constant `LINK_TTL_SECONDS`
**Files**: `exports/links.py`, `tests/exports/test_link_expiry.py`
**Covers**: AC1, AC2, AC4
**Commit**: `feat(exports): add the export link expiry rule`

#### Step 1.2: Enforce in the download handler

**Complexity**: standard
**IMPLEMENT**: In the download handler, look up the link by token; return 404 `LINK_UNKNOWN` when absent, 410 `LINK_EXPIRED` when `is_expired`, otherwise stream the file
**TEST**: Handler tests for a 23h59m link (200 with bytes), a 24h link (410, empty body), token `zz-unknown` (404, `LINK_UNKNOWN`), and two links for one export where only the newer one downloads after 25 hours
**REFACTOR**: Return all three error shapes from one `link_error(code)` helper
**Files**: `exports/download.py`, `tests/exports/test_link_expiry.py`
**Covers**: AC1, AC2, AC3, AC4
**Commit**: `feat(exports): refuse expired export links`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] Linter passes
- [ ] `/code-review` passes

## Risks & Open Questions

- Links already in circulation expire 24 hours after this ships, counted from their creation time, which the `links` table already stores.
