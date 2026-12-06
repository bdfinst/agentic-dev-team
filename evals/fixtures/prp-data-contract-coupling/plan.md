# Plan: Sales by region

**Created**: 2026-11-26
**Branch**: feat/sales-by-region
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Regional managers ask for sales totals per region, but the sales CSV export
has no region and the summary tool only prints a grand total. Add a region to
each exported sale and a per-region summary.

## Acceptance Criteria

- [ ] AC1: Each row of the sales CSV export has a `region` column holding the sale's region code, or `UNASSIGNED` when the sale has none.
- [ ] AC2: `summarize_by_region(csv_text)` returns the total sales amount per region code, listing `UNASSIGNED` last.
- [ ] AC3: `sales-summary --by-region` prints one line per region with its total.

## Slices

### Slice 1: Region column in the export

**Depends-on:** none
**Files:** `exports/sales_csv.py`, `tests/exports/test_sales_csv.py`

**Behavior:**

```gherkin
Feature: Region in the sales export

  Scenario: Sales carry their region
    # Still passes if: the column order of the other fields changes
    Given a sale in region "EMEA" and a sale with no region
    When the sales are exported as CSV
    Then the rows hold "EMEA" and "UNASSIGNED" in the region column
```

**Steps:**

#### Step 1.1: Add the column

**Complexity**: standard
**IMPLEMENT**: Append `region` as the last column of the export, writing `UNASSIGNED` when the sale has no region
**TEST**: Export two sales and assert the header ends in `region` and the two region values
**REFACTOR**: None
**Files**: `exports/sales_csv.py`, `tests/exports/test_sales_csv.py`
**Covers**: AC1
**Commit**: `feat(exports): add region to the sales export`

### Slice 2: Per-region summary

**Depends-on:** none
**Files:** `reports/region_summary.py`, `tests/reports/test_region_summary.py`

**Behavior:**

```gherkin
Feature: Per-region summary

  Scenario: Totals per region
    # Still passes if: regions are listed in reverse alphabetical order
    Given sales of 100 and 50 in "EMEA", 70 in "APAC" and 20 with no region
    When the sales are exported and the export is summarized by region
    Then the totals are "APAC" 70, "EMEA" 150 and "UNASSIGNED" 20, in that order
```

**Steps:**

#### Step 2.1: `summarize_by_region`

**Complexity**: standard
**IMPLEMENT**: Add `summarize_by_region(csv_text)`, summing the `amount` column of the sales CSV export by its `region` column and putting `UNASSIGNED` last
**TEST**: Export four sales with `export_sales` and assert that `summarize_by_region` of that output gives the three totals in order
**REFACTOR**: Parse with the standard `csv.DictReader`
**Files**: `reports/region_summary.py`, `tests/reports/test_region_summary.py`
**Covers**: AC2
**Commit**: `feat(reports): summarize sales by region`

### Slice 3: Command-line flag

**Depends-on:** 1, 2
**Files:** `reports/cli.py`, `tests/reports/test_cli.py`

**Behavior:**

```gherkin
Feature: sales-summary flag

  Scenario: Per-region listing
    # Still passes if: the lines are indented
    Given the sales export holds sales in "APAC" and "EMEA"
    When the operator runs "sales-summary --by-region"
    Then one line per region is printed with its total
```

**Steps:**

#### Step 3.1: `--by-region`

**Complexity**: standard
**IMPLEMENT**: Add `--by-region` to the `sales-summary` parser; read the export, call `summarize_by_region`, print one line per region
**TEST**: Run `main(["--by-region"])` against a fixture export and assert the printed lines
**REFACTOR**: Extract `format_totals(totals)`
**Files**: `reports/cli.py`, `tests/reports/test_cli.py`
**Covers**: AC3
**Commit**: `feat(reports): add --by-region`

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
