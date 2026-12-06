# Plan: `usage-report` CSV output and a minimum-usage filter

**Created**: 2026-11-23
**Branch**: feat/usage-report-csv
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Finance imports the `usage-report` table into a spreadsheet by hand, and the
report lists every account even when most used nothing. Add a `--csv` output
mode and a `--min-calls` filter.

## Acceptance Criteria

- [ ] AC1: `format_csv(rows)` returns CSV text with the header `account,calls,bytes` and one line per row.
- [ ] AC2: `filter_min_calls(rows, minimum)` keeps only rows with `calls >= minimum`; a negative `minimum` raises `ValueError`.
- [ ] AC3: `usage-report --min-calls 100 --csv` prints the filtered rows as CSV; without `--csv` it prints the existing table.

## Slices

### Slice 1: CSV formatter

**Depends-on:** none
**Files:** `usage/format_csv.py`, `usage/schema.py`, `tests/test_format_csv.py`

**Behavior:**

```gherkin
Feature: CSV formatting

  Scenario: Rows become CSV lines
    # Still passes if: the line ending is changed from LF to CRLF
    Given usage rows for accounts "acme" with 120 calls and "bolt" with 4 calls
    When the rows are formatted as CSV
    Then the output has the header "account,calls,bytes" and two data lines
```

**Steps:**

#### Step 1.1: `format_csv`

**Complexity**: standard
**IMPLEMENT**: Pure function `format_csv(rows) -> str`, with the column names kept in `usage/schema.py`
**TEST**: Zero rows give only the header; two rows give two lines with the account, calls and bytes in order
**REFACTOR**: Reuse the existing `Row.as_tuple()`
**Files**: `usage/format_csv.py`, `usage/schema.py`, `tests/test_format_csv.py`
**Covers**: AC1
**Commit**: `feat(usage): add CSV formatter`

### Slice 2: Minimum-calls filter

**Depends-on:** none
**Files:** `usage/filters.py`, `usage/schema.py`, `tests/test_filters.py`

**Behavior:**

```gherkin
Feature: Minimum-calls filter

  Scenario: Quiet accounts are dropped
    # Still passes if: rows are returned in reverse order
    Given rows with 120 calls and 4 calls
    When rows are filtered with a minimum of 100
    Then only the 120-call row remains

  Scenario: Negative minimum is rejected
    # Still passes if: the error message wording changes
    When rows are filtered with a minimum of -1
    Then the filter fails with a ValueError
```

**Steps:**

#### Step 2.1: `filter_min_calls`

**Complexity**: standard
**IMPLEMENT**: Pure function `filter_min_calls(rows, minimum: int)`, with the column names kept in `usage/schema.py`
**TEST**: A row at exactly the minimum is kept, one below is dropped, a negative minimum raises
**REFACTOR**: Name the guard `require_non_negative`
**Files**: `usage/filters.py`, `usage/schema.py`, `tests/test_filters.py`
**Covers**: AC2
**Commit**: `feat(usage): add minimum-calls filter`

### Slice 3: Wire the flags into the CLI

**Depends-on:** 1, 2
**Files:** `usage/cli.py`, `tests/test_cli.py`

**Behavior:**

```gherkin
Feature: CLI flags

  Scenario: Filtered CSV report
    # Still passes if: the table output's column widths change
    Given rows with 120 calls and 4 calls
    When the operator runs "usage-report --min-calls 100 --csv"
    Then stdout is CSV holding only the 120-call row
```

**Steps:**

#### Step 3.1: Add `--csv` and `--min-calls`

**Complexity**: standard
**IMPLEMENT**: Add both flags to the argument parser; call `filter_min_calls` then `format_csv` or the existing table
**TEST**: Run `main(["--min-calls", "100", "--csv"])` and parse stdout
**REFACTOR**: Extract `render(rows, as_csv)`
**Files**: `usage/cli.py`, `tests/test_cli.py`
**Covers**: AC3
**Commit**: `feat(usage): add --csv and --min-calls flags`

## Parallelization

```mermaid
graph TD
  S1[Slice 1] --> S3[Slice 3]
  S2[Slice 2] --> S3
```

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1, 2 |
| 2 | 3 |
