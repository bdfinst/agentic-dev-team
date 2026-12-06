# Plan: Dashboard layout templates

**Created**: 2026-12-01
**Branch**: feat/layout-templates
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

New users start with an empty dashboard and 38% never add a widget. Offer
three ready-made layouts (Sales, Support, Operations) that a user can apply
from the dashboard toolbar.

## Acceptance Criteria

- [ ] AC1: The dashboard toolbar has a "Layouts" menu listing the three templates by name.
- [ ] AC2: Choosing a template from the menu applies it: the dashboard shows that template's widgets in its positions.
- [ ] AC3: The "Layouts" menu opens with Enter or Space, moves between templates with the arrow keys, applies the focused template with Enter, and closes with Escape returning focus to the "Layouts" button.
- [ ] AC4: Applying a template shows a "Applying layout..." indicator on the dashboard until the widgets have loaded.
- [ ] AC5: Removing a single widget with its "x" button asks "Remove this widget?" with Remove and Cancel buttons before removing it.

## Slices

### Slice 1: Layouts menu

**Depends-on:** none
**Files:** `web/dashboard/LayoutsMenu.tsx`, `web/dashboard/LayoutsMenu.test.tsx`, `web/dashboard/templates.ts`

**Behavior:**

```gherkin
Feature: Dashboard layout templates

  Scenario: Applying a template
    # Still passes if: the menu entries are sorted alphabetically
    Given user "dana" has the dashboard open
    When "dana" chooses "Support" from the "Layouts" menu
    Then the dashboard shows the Support widgets in their template positions

  Scenario: Keyboard use
    # Still passes if: the menu animation is removed
    Given "dana" has keyboard focus on the "Layouts" button
    When "dana" presses Enter, then the down arrow, then Enter
    Then the second template is applied
    And keyboard focus is on the "Layouts" button

  Scenario: Removing a widget asks first
    # Still passes if: the Remove button is red
    Given "dana" has the Sales widgets on the dashboard
    When "dana" presses the "x" on one widget
    Then the dialog "Remove this widget?" appears with Remove and Cancel
    And the widget is removed only after "Remove" is pressed
```

**Steps:**

#### Step 1.1: Template data

**Complexity**: trivial
**IMPLEMENT**: Define the three templates as widget lists with positions in `web/dashboard/templates.ts`
**TEST**: Each template has a name and at least 3 widgets with distinct positions
**REFACTOR**: None
**Files**: `web/dashboard/templates.ts`
**Covers**: AC1
**Commit**: `feat(web): define dashboard layout templates`

#### Step 1.2: Menu and apply

**Complexity**: standard
**IMPLEMENT**: Add `LayoutsMenu` with the arrow-key, Enter and Escape behavior and focus return. Choosing a template replaces the user's current widgets and positions with the template's and saves the result as the user's layout, showing "Applying layout..." until the widgets load. Add the "Remove this widget?" dialog to the widget "x" button
**TEST**: Component tests for the menu list, keyboard use and focus return, applying each template, the loading indicator, and the removal dialog with Cancel and Remove
**REFACTOR**: Extract `useFocusReturn`
**Files**: `web/dashboard/LayoutsMenu.tsx`, `web/dashboard/LayoutsMenu.test.tsx`
**Covers**: AC1, AC2, AC3, AC4, AC5
**Commit**: `feat(web): add the layouts menu`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1 |

## Pre-PR Quality Gate

- [ ] All tests pass
- [ ] `/code-review` passes
