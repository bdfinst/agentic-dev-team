---
id: test-review-mechanics-masks-python-comment-apostrophe-as
created: 2026-12-08T00:00:00Z
status: resolved
confidence: confirmed
---

# test_review_mechanics masks a Python comment apostrophe as a string start

## Problem

- **Actual behavior**: An apostrophe in a Python `#` comment opens a fake string in the code masker. Real `)` characters after it are blanked, so a test signature's closing paren is found lines later and the test body comes out empty. Result: false `no-assertion` errors and `mechanicalFail: true` (22 on PR #2599's `test_web_prototype_server.py`), or a false `parse-failure`.
- **Expected behavior**: A Python `#` comment is masked to end of line; quotes inside it are inert. A `#` inside a string literal stays string content. JS/TS `#` (private fields) is not a comment.
- **Reproduction**: check out PR #2599 to a worktree `<wt>`, then `python3 plugins/dev-team/scripts/test_review_mechanics.py <wt> plugins/dev-team/tests/scripts/test_web_prototype_server.py` → `mechanicalFail: true`, 22 `no-assertion` findings

## Root Cause Analysis

The test-review mechanics script masks string literals and comments before depth-counting parens. Its masker knows only `//` and `/* */` comments, which suit JS/TS/C#/Java. It has no language input, so for Python a `#` comment is live text and any `'`/`"` in it opens a string that runs to the next quote, possibly hundreds of lines later. The Python test-region extractor then depth-counts over that masked copy and finds the wrong closing paren. Evidence: the PR #2599 file reproduces 22 `no-assertion` findings; a minimal file (multi-line signature with `# the caller's x` comment, followed by a helper containing `')'`) gives an empty body for an asserting test.

## TDD Fix Plan

1. **RED**: Write a test that runs `analyze_file` on a Python test file whose multi-line signature carries a `#` comment with an apostrophe, followed by a helper whose body has a quoted `)`; assert zero `no-assertion` and zero `parse-failure` findings and `mechanicalFail` false. Add a guard test that a `#` inside a Python string default (`"#'"`) is still string content (no findings).
   **GREEN**: Give the masker a language argument; for Python, mask `#` to end of line when it appears outside a string. Pass the language from `analyze_file`.

**REFACTOR**: None expected.

## Acceptance Criteria

- [ ] Root cause is addressed (not just symptom)
- [ ] All new tests pass
- [ ] Existing tests still pass
- [ ] No regressions introduced
- [ ] PR #2599's `test_web_prototype_server.py` gives zero `no-assertion` findings

## Resolution

`_mask_code` now takes the file language. For Python it masks `#` comments to end of line (quotes inside are inert) and no longer treats `//`/`/*` as comments; a `#` inside a string stays string content. `analyze_file` passes the language. PR #2599's `test_web_prototype_server.py` now gives zero findings.

Files: `plugins/dev-team/scripts/test_review_mechanics.py`, `plugins/dev-team/tests/scripts/test_test_review_mechanics.py`.
