# Plan: Request time off from the employee portal

**Created**: 2026-11-30
**Branch**: feat/time-off-request
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Employees email HR to request time off (about 240 emails a month), and HR
re-types each one into the leave system. Add a request form to the portal.

## Acceptance Criteria

- [ ] AC1: The portal home page has a "Request time off" button that opens the request form.
- [ ] AC2: The form has four fields: start date, end date, leave type, and an optional note of up to 200 characters.
- [ ] AC3: An end date before the start date is flagged under the end-date field as soon as the field loses focus, with the text "End date must be on or after the start date", and the Submit button stays disabled until it is fixed.
- [ ] AC4: While a request is being sent, the Submit button shows "Sending..." and is disabled.
- [ ] AC5: A request that overlaps leave the employee already has is rejected by the server with HTTP 409; the page reloads showing the message "You already have leave from <date> to <date>." in a banner above an empty request form.
- [ ] AC6: A saved request shows a confirmation page with the dates and a "Back to home" link.

## Slices

### Slice 1: Request form

**Depends-on:** none
**Files:** `web/portal/TimeOffForm.tsx`, `web/portal/TimeOffForm.test.tsx`, `api/leave/request.ts`, `api/leave/request.test.ts`

**Behavior:**

```gherkin
Feature: Time off request

  Scenario: Employee requests leave
    # Still passes if: the confirmation page shows the request id
    Given employee "dana" is on the portal home page
    When "dana" requests leave from 2026-12-21 to 2026-12-23 of type "annual"
    Then the confirmation page shows 2026-12-21 to 2026-12-23

  Scenario: End date before start date
    # Still passes if: the field border color changes
    Given "dana" has the request form open with start date 2026-12-21
    When "dana" enters the end date 2026-12-18 and leaves the field
    Then the text "End date must be on or after the start date" appears under the end-date field
    And the Submit button is disabled

  Scenario: Request in flight
    # Still passes if: the spinner animation changes
    Given "dana" has filled in a valid request
    When "dana" presses Submit
    Then the Submit button shows "Sending..." and is disabled

  Scenario: Overlapping leave
    # Still passes if: the banner color changes
    Given "dana" already has leave from 2026-12-21 to 2026-12-23
    When "dana" requests leave from 2026-12-22 to 2026-12-24
    Then a banner says "You already have leave from 2026-12-21 to 2026-12-23."
```

**Steps:**

#### Step 1.1: Request endpoint

**Complexity**: standard
**IMPLEMENT**: `POST /leave/requests` stores a request and returns 201, or 409 with the overlapping dates when the employee already has leave in the range
**TEST**: A free range gives 201; an overlapping range gives 409 with the existing range
**REFACTOR**: Reuse the date-range overlap helper from the calendar module
**Files**: `api/leave/request.ts`, `api/leave/request.test.ts`
**Covers**: AC5, AC6
**Commit**: `feat(api): accept time off requests`

#### Step 1.2: Request form

**Complexity**: standard
**IMPLEMENT**: Add `TimeOffForm` with the four fields, blur validation of the end date, the in-flight state, and the confirmation page. On a 409, reload the page with the overlap banner above a new empty form
**TEST**: Component tests for the home-page button, the end-date message and disabled Submit, the "Sending..." state, the 409 banner, and the confirmation page
**REFACTOR**: Extract `DateRangeFields`
**Files**: `web/portal/TimeOffForm.tsx`, `web/portal/TimeOffForm.test.tsx`
**Covers**: AC1, AC2, AC3, AC4, AC5, AC6
**Commit**: `feat(web): add the time off request form`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] `/code-review` passes
