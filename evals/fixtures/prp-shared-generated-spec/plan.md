# Plan: Refund and dispute endpoints for the payments API

**Created**: 2026-11-25
**Branch**: feat/refund-dispute-endpoints
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

Partners call support to start refunds and to open disputes because the
payments API has no endpoints for either. Add `POST /v1/refunds` and
`POST /v1/disputes`, and publish both in the partner documentation.

## Acceptance Criteria

- [ ] AC1: `POST /v1/refunds` with a paid payment id and an amount up to the payment total returns 201 and the refund id.
- [ ] AC2: `POST /v1/disputes` with a payment id and a reason code returns 201 and the dispute id.
- [ ] AC3: The partner documentation lists both endpoints with their request and response fields.

## Slices

### Slice 1: Refund endpoint

**Depends-on:** none
**Files:** `api/refunds.py`, `tests/api/test_refunds.py`

**Behavior:**

```gherkin
Feature: Refund endpoint

  Scenario: Partial refund of a paid payment
    # Still passes if: the refund id uses a different prefix
    Given payment "pay_1" was paid for 5000 cents
    When the partner posts a refund of 2000 cents for "pay_1"
    Then the response status is 201
    And the response holds a refund id
```

**Steps:**

#### Step 1.1: Refund handler

**Complexity**: standard
**IMPLEMENT**: Add the `POST /v1/refunds` handler in `api/refunds.py`, then regenerate the committed API description with `make openapi`
**TEST**: Post a 2000-cent refund for a 5000-cent payment and assert 201 and a refund id
**REFACTOR**: Share amount validation with the existing charge handler
**Files**: `api/refunds.py`, `tests/api/test_refunds.py`
**Covers**: AC1
**Commit**: `feat(api): add the refund endpoint`

### Slice 2: Dispute endpoint

**Depends-on:** none
**Files:** `api/disputes.py`, `tests/api/test_disputes.py`

**Behavior:**

```gherkin
Feature: Dispute endpoint

  Scenario: Opening a dispute
    # Still passes if: the dispute id uses a different prefix
    Given payment "pay_1" was paid for 5000 cents
    When the partner posts a dispute for "pay_1" with reason "duplicate"
    Then the response status is 201
    And the response holds a dispute id
```

**Steps:**

#### Step 2.1: Dispute handler

**Complexity**: standard
**IMPLEMENT**: Add the `POST /v1/disputes` handler in `api/disputes.py`, then regenerate the committed API description with `make openapi`
**TEST**: Post a dispute with reason `duplicate` and assert 201 and a dispute id
**REFACTOR**: Reuse the reason-code enum from the existing chargeback code
**Files**: `api/disputes.py`, `tests/api/test_disputes.py`
**Covers**: AC2
**Commit**: `feat(api): add the dispute endpoint`

### Slice 3: Partner documentation

**Depends-on:** 1, 2
**Files:** `docs/partners/refunds-and-disputes.md`

**Behavior:**

```gherkin
Feature: Partner documentation

  Scenario: Both endpoints are documented
    # Still passes if: the page is moved to another docs section
    Given the refund and dispute endpoints exist
    When a partner opens the refunds and disputes page
    Then it lists both endpoints with their request and response fields
```

**Steps:**

#### Step 3.1: Write the page

**Complexity**: trivial
**IMPLEMENT**: Write the page from the regenerated API description
**TEST**: Docs link check passes and the page names both paths
**REFACTOR**: None
**Files**: `docs/partners/refunds-and-disputes.md`
**Covers**: AC3
**Commit**: `docs(partners): document refunds and disputes`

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
