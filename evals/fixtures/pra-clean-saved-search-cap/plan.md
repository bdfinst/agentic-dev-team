# Plan: Cap saved searches per user

**Created**: 2026-11-16
**Branch**: feat/saved-search-cap
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Users can save any number of searches, and 40 accounts now hold more than 500
each, which slows the sidebar that lists them. Cap each user at 20 saved
searches. Searches saved before this change stay untouched.

## Acceptance Criteria

- [ ] AC1: A user with 0 to 19 saved searches who saves one more gets HTTP 201, and the saved-search count rises by exactly 1.
- [ ] AC2: A user with exactly 20 saved searches who saves another gets HTTP 422 with error code `SEARCH_LIMIT`, and the count stays 20.
- [ ] AC3: A user with 20 saved searches who deletes one can then save a new one (HTTP 201), ending again at 20.
- [ ] AC4: A save request whose `name` is missing, not a string, or longer than 60 characters gets HTTP 422 with error code `SEARCH_NAME`, and the count is unchanged. A name error is reported before the limit error when both apply.
- [ ] AC5: A user who already holds more than 20 saved searches keeps all of them; their save attempts get `SEARCH_LIMIT`, and listing and deleting their searches still work.

## Slices

### Slice 1: Limit and name rules on save

**Depends-on:** none
**Files:** `searches/limits.py`, `searches/handler.py`, `tests/searches/test_save_limit.py`

**Behavior:**

```gherkin
Feature: Saved-search cap

  Scenario Outline: Saving below and at the cap
    # Still passes if: the 201 body omits the new search's id
    Given user "dana" has <before> saved searches
    When "dana" saves a search named "weekly report"
    Then the response status is <status>
    And "dana" has <after> saved searches

    Examples:
      | before | status | after |
      | 0      | 201    | 1     |
      | 19     | 201    | 20    |
      | 20     | 422    | 20    |

  Scenario: Limit error carries its code
    # Still passes if: the human-readable message wording changes
    Given user "dana" has 20 saved searches
    When "dana" saves a search named "weekly report"
    Then the error code is "SEARCH_LIMIT"

  Scenario: Deleting frees a slot
    # Still passes if: the deleted search is soft-deleted in storage
    Given user "dana" has 20 saved searches
    When "dana" deletes one saved search
    And "dana" saves a search named "monthly report"
    Then the last response status is 201
    And "dana" has 20 saved searches

  Scenario Outline: Invalid names are rejected before the limit is checked
    # Still passes if: the name check trims surrounding spaces first
    Given user "dana" has <before> saved searches
    When "dana" saves a search with name <name>
    Then the response status is 422
    And the error code is "SEARCH_NAME"
    And "dana" has <before> saved searches

    Examples:
      | before | name                        |
      | 3      | (no name field)             |
      | 3      | the number 7                |
      | 3      | a string of 61 characters   |
      | 20     | the number 7                |

  Scenario: Existing over-limit user keeps everything
    # Still passes if: listing is sorted by name instead of date
    Given user "lee" has 35 saved searches from before the cap
    When "lee" saves a search named "weekly report"
    Then the error code is "SEARCH_LIMIT"
    And "lee" has 35 saved searches
    And "lee" can list and delete any of them
```

**Steps:**

#### Step 1.1: Count and name rules

**Complexity**: standard
**IMPLEMENT**: Add `check_save(name, current_count)` in `searches/limits.py` returning `None`, `SEARCH_NAME`, or `SEARCH_LIMIT`; the name check runs first
**TEST**: Table test over counts 0, 19, 20, 35 and names missing, `7`, 60 characters, 61 characters; assert the exact code for each, including count 20 with a bad name giving `SEARCH_NAME`
**REFACTOR**: Hold the limit of 20 and the name length of 60 as two named constants
**Files**: `searches/limits.py`, `tests/searches/test_save_limit.py`
**Covers**: AC1, AC2, AC4, AC5
**Commit**: `feat(searches): add saved-search cap rules`

#### Step 1.2: Enforce in the save handler

**Complexity**: standard
**IMPLEMENT**: Call `check_save` in the save handler before inserting (422 with the code on failure); leave list and delete handlers unchanged
**TEST**: Handler tests for a user at 19, 20, and 35 saved searches: 201 adds one, 422 adds none; delete from 20 then save gives 201; the 35-search user can still list all 35 and delete one
**REFACTOR**: Map `SEARCH_LIMIT` and `SEARCH_NAME` to statuses in the existing error table
**Files**: `searches/handler.py`, `tests/searches/test_save_limit.py`
**Covers**: AC1, AC2, AC3, AC4, AC5
**Commit**: `feat(searches): enforce the cap when saving`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] Linter passes
- [ ] `/code-review` passes

## Risks & Open Questions

- Two saves racing at 19 searches could both pass the check; the handler counts and inserts in one transaction, so the second sees 20.
