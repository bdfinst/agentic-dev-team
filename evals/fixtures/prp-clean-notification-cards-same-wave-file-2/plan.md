# Plan: Email and push cards on the notification settings page

**Created**: 2026-11-24
**Branch**: feat/notification-cards
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

The notification settings page is one long form, and 31% of users who open it
leave without saving. Split it into an email card and a push card, each saved
on its own.

## Acceptance Criteria

- [ ] AC1: The email card lists the three email topics, each with an on/off switch, and a Save button that stores only the email topics.
- [ ] AC2: The push card lists the two push topics, each with an on/off switch, and a Save button that stores only the push topics.
- [ ] AC3: The settings page shows the email card above the push card, and saving one card leaves the other card's stored values unchanged.

## Slices

### Slice 1: Email card

**Depends-on:** none
**Files:** `prefs/email_card.py`, `tests/prefs/conftest.py`, `tests/prefs/test_email_card.py`

**Behavior:**

```gherkin
Feature: Email card

  Scenario: Saving the email card
    # Still passes if: the card heading text changes
    Given a user with all email topics on
    When the user turns off "weekly digest" and saves the email card
    Then the stored email topics hold "weekly digest" as off and the other two as on
```

**Steps:**

#### Step 1.1: Email card

**Complexity**: standard
**IMPLEMENT**: Add `render_email_card(prefs)` and `save_email_card(user, form)`, which writes only the three email topics, with a user fixture added to `tests/prefs/conftest.py`
**TEST**: Save with one topic off and assert the three stored email values; assert the push values are untouched
**REFACTOR**: Share the switch rendering with the push card through the existing `switch()` helper
**Files**: `prefs/email_card.py`, `tests/prefs/conftest.py`, `tests/prefs/test_email_card.py`
**Covers**: AC1
**Commit**: `feat(prefs): add the email notification card`

### Slice 2: Push card

**Depends-on:** none
**Files:** `prefs/push_card.py`, `tests/prefs/conftest.py`, `tests/prefs/test_push_card.py`

**Behavior:**

```gherkin
Feature: Push card

  Scenario: Saving the push card
    # Still passes if: the card heading text changes
    Given a user with both push topics on
    When the user turns off "mentions" and saves the push card
    Then the stored push topics hold "mentions" as off and the other as on
```

**Steps:**

#### Step 2.1: Push card

**Complexity**: standard
**IMPLEMENT**: Add `render_push_card(prefs)` and `save_push_card(user, form)`, which writes only the two push topics, with a user fixture added to `tests/prefs/conftest.py`
**TEST**: Save with one topic off and assert the two stored push values; assert the email values are untouched
**REFACTOR**: Use the existing `switch()` helper
**Files**: `prefs/push_card.py`, `tests/prefs/conftest.py`, `tests/prefs/test_push_card.py`
**Covers**: AC2
**Commit**: `feat(prefs): add the push notification card`

### Slice 3: Compose the page

**Depends-on:** 1, 2
**Files:** `prefs/page.py`, `tests/prefs/test_page.py`

**Behavior:**

```gherkin
Feature: Settings page

  Scenario: Cards appear in order and save independently
    # Still passes if: the page title changes
    Given a user with all topics on
    When the user opens the notification settings page
    Then the email card appears above the push card
    And saving the push card leaves the stored email topics unchanged
```

**Steps:**

#### Step 3.1: Page composition

**Complexity**: standard
**IMPLEMENT**: Render `render_email_card` then `render_push_card` in `prefs/page.py` and route each Save to its own `save_*` function
**TEST**: Render the page and assert the email card precedes the push card; post the push form and assert stored email topics are unchanged
**REFACTOR**: Extract `page_sections()` returning the ordered cards
**Files**: `prefs/page.py`, `tests/prefs/test_page.py`
**Covers**: AC3
**Commit**: `feat(prefs): compose the notification settings page`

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
