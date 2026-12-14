# Plan: Month-over-month revenue on the finance summary

**Created**: 2026-11-20
**Branch**: feat/summary-revenue-trend
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

The finance summary shows what is outstanding but not whether billing is
growing, so finance copies figures into a spreadsheet each month. Add the
billed total for a month and its percentage change from the month before.

## Acceptance Criteria

- [ ] AC1: `percent_change(previous, current)` returns `(current - previous) / previous * 100` rounded to one decimal place, and returns `None` when `previous` is 0.
- [ ] AC2: `SummaryService.monthly_revenue(month)` returns the billed total for `month` in cents and its `percent_change` from the preceding month.
- [ ] AC3: For a month that has no invoices, the billed total is 0 and the change is `None`.

## Slices

### Slice 1: Revenue trend

**Depends-on:** none
**Files:** `billing/summary.py`, `tests/billing/test_revenue_trend.py`

**Behavior:**

```gherkin
Feature: Month-over-month revenue

  Scenario: Growth over the previous month
    # Still passes if: the percentage is shown with two decimals
    Given October billed 120000 cents and November billed 150000 cents
    When the finance summary reports revenue for November
    Then the billed total is 150000 cents and the change is 25.0 percent

  Scenario: Previous month had no billing
    # Still passes if: the billed total is formatted with a currency symbol
    Given October billed 0 cents and November billed 150000 cents
    When the finance summary reports revenue for November
    Then the billed total is 150000 cents and there is no change figure

  Scenario: Month with no invoices
    # Still passes if: the month label is lower case
    Given no invoices exist for December
    When the finance summary reports revenue for December
    Then the billed total is 0 cents and there is no change figure
```

**Steps:**

#### Step 1.1: `percent_change`

**Complexity**: standard
**IMPLEMENT**: Add the pure function `percent_change(previous, current)` to `billing/summary.py`
**TEST**: 120000 to 150000 gives 25.0; 150000 to 120000 gives -20.0; previous 0 gives `None`
**REFACTOR**: None
**Files**: `billing/summary.py`, `tests/billing/test_revenue_trend.py`
**Covers**: AC1
**Commit**: `feat(billing): add percent_change`

#### Step 1.2: `SummaryService.monthly_revenue`

**Complexity**: standard
**IMPLEMENT**: Add `monthly_revenue(month)` to `SummaryService`. It reads the billed total for `month` and for the month before it from `billing.queries.monthly_totals`, which already groups invoices by month for the finance CSV export, so no new repository method is needed, then returns the total and `percent_change` of the two
**TEST**: Seed October and November totals and assert 150000 and 25.0; seed a zero October and assert `None`; ask for December with nothing seeded and assert 0 and `None`
**REFACTOR**: Extract `previous_month(month)` as a pure function
**Files**: `billing/summary.py`, `tests/billing/test_revenue_trend.py`
**Covers**: AC2, AC3
**Commit**: `feat(billing): report monthly revenue and its change`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] `/code-review` passes

## Risks & Open Questions

- The summary page that renders these figures is a separate plan owned by the finance-tools team.
