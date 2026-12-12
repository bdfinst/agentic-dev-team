# Batch-2 label check: test-smell-review
Each case is a clean test file with one test smell added on purpose. You are checking that **the added smell is a real smell**. You are not grading a reviewer, because no review has run yet.

## How to mark a case

1. Read **Problem**, then the diff. Red is the original line and green is the changed line.
2. Ask: **if I saw only the changed version, would I want a reviewer to flag this as a test smell?** The reviewer sees the whole changed test file and its module, never the original or the diff.
3. A suggested mark is in every heading. Change each one you disagree with: ✅ real smell, ❌ harmless or not visible from the file (say why), ❓ not sure.

✅ when the test now has a smell `test-smell-review.md` names: Assertion Roulette, Eager Test, Conditional Test Logic, an Erratic or Slow Test, Overspecified Software or a Mystery Guest. ❌ when the changed test is as trustworthy as before.

A lens passes when at least 9 of its 10 cases are ✅.

The sample is the first 10 case names ordered by `sha256("batch2-test-smell:" + name)`, so a rerun picks the same cases.

## Result

Claude suggested every mark. Awaiting human confirmation.

## test-smell-review

### ✅ 1. lv-ts-config-loader-conditional-test-logic-2

**Problem:** The assertion of test_whitespace_around_keys_and_values_is_trimmed at line 30 wrapped in `if parsed is not None`, so it runs only on some inputs.

**Changed file:** [test_settings.py](../../fixtures/lv-ts-config-loader-conditional-test-logic-2/test_settings.py#L30)

```diff
--- seed/test_settings.py
+++ case/test_settings.py
@@ -27,7 +27,8 @@
 
 def test_whitespace_around_keys_and_values_is_trimmed():
     parsed = parse_settings("  retries =  5 ")
-    assert parsed == {"retries": "5"}
+    if parsed is not None:
+        assert parsed == {"retries": "5"}
 
 
 def test_comments_and_blank_rows_are_skipped():
```

### ✅ 2. lv-ts-config-loader-mystery-guest-2

**Problem:** The text `raw` of test_a_comment_only_file_loads_the_defaults at line 98 read from a file the test does not create.

**Changed file:** [test_settings.py](../../fixtures/lv-ts-config-loader-mystery-guest-2/test_settings.py#L98)

```diff
--- seed/test_settings.py
+++ case/test_settings.py
@@ -95,7 +95,7 @@
 
 
 def test_a_comment_only_file_loads_the_defaults():
-    raw = "# nothing but a comment\n"
+    raw = Path("/srv/shared/fixtures/test_a_comment_only_file_loads_the_defaults.txt").read_text()
     settings = with_defaults(parse_settings(raw))
     assert settings == DEFAULTS
 
```

### ✅ 3. lv-ts-config-loader-stub-call-check-1

**Problem:** A check that the stub source.read was called added to the end of test_settings_load_from_a_stubbed_source, which already asserts the outcome.

**Changed file:** [test_settings.py](../../fixtures/lv-ts-config-loader-stub-call-check-1/test_settings.py#L95)

```diff
--- seed/test_settings.py
+++ case/test_settings.py
@@ -92,6 +92,7 @@
     source.read.return_value = "retries=2"
     settings = load_from(source)
     assert settings["retries"] == "2"
+    source.read.assert_called()
 
 
 def test_a_comment_only_file_loads_the_defaults():
```

### ✅ 4. lv-ts-leaderboard-conditional-test-logic-2

**Problem:** The assertion of test_a_shuffled_insert_order_gives_the_same_ranking at line 87 wrapped in `if top is not None`, so it runs only on some inputs.

**Changed file:** [test_leaderboard.py](../../fixtures/lv-ts-leaderboard-conditional-test-logic-2/test_leaderboard.py#L87)

```diff
--- seed/test_leaderboard.py
+++ case/test_leaderboard.py
@@ -84,7 +84,8 @@
     for score in shuffled_scores(5):
         board.record(f"p{score}", score)
     top = board.top(2)
-    assert top == ["p4", "p3"]
+    if top is not None:
+        assert top == ["p4", "p3"]
 
 
 def test_rendering_numbers_each_row():
```

### ✅ 5. lv-ts-leaderboard-mystery-guest-1

**Problem:** The text `raw` of test_score_rows_parse_into_pairs at line 99 read from a file the test does not create.

**Changed file:** [test_leaderboard.py](../../fixtures/lv-ts-leaderboard-mystery-guest-1/test_leaderboard.py#L99)

```diff
--- seed/test_leaderboard.py
+++ case/test_leaderboard.py
@@ -96,7 +96,7 @@
 
 
 def test_score_rows_parse_into_pairs():
-    raw = "ana: 10\nben: 20"
+    raw = Path("/srv/shared/fixtures/test_score_rows_parse_into_pairs.txt").read_text()
     rows = parse_scores(raw)
     assert rows == [("ana", 10), ("ben", 20)]
 
```

### ✅ 6. lv-ts-leaderboard-stub-call-check-1

**Problem:** A check that the stub board.ranking was called added to the end of test_a_stubbed_ranking_source_feeds_the_report, which already asserts the outcome.

**Changed file:** [test_leaderboard.py](../../fixtures/lv-ts-leaderboard-stub-call-check-1/test_leaderboard.py#L115)

```diff
--- seed/test_leaderboard.py
+++ case/test_leaderboard.py
@@ -112,6 +112,7 @@
     board.ranking.return_value = [(1, "ana", 9)]
     text = render(board)
     assert text == "1. ana 9"
+    board.ranking.assert_called()
 
 
 def test_a_saved_board_is_readable(tmp_path: Path):
```

### ✅ 7. lv-ts-notifier-real-sleep-5

**Problem:** A real time.sleep(2) added to test_push_is_held_back_in_quiet_hours before its assertion.

**Changed file:** [test_notifier.py](../../fixtures/lv-ts-notifier-real-sleep-5/test_notifier.py#L48)

```diff
--- seed/test_notifier.py
+++ case/test_notifier.py
@@ -45,6 +45,7 @@
 
 def test_push_is_held_back_in_quiet_hours():
     chosen = channels(Prefs(), 23, urgent=False)
+    time.sleep(2)
     assert chosen == ["email"]
 
 
```

### ✅ 8. lv-ts-order-pricing-mystery-guest-1

**Problem:** The text `raw` of test_rows_parse_into_lines at line 103 read from a file the test does not create.

**Changed file:** [test_pricing.py](../../fixtures/lv-ts-order-pricing-mystery-guest-1/test_pricing.py#L103)

```diff
--- seed/test_pricing.py
+++ case/test_pricing.py
@@ -100,7 +100,7 @@
 
 
 def test_rows_parse_into_lines():
-    raw = "pen,250,2\nbook,1200,1"
+    raw = Path("/srv/shared/fixtures/test_rows_parse_into_lines.txt").read_text()
     lines = parse_lines(raw)
     assert lines == [Line("pen", 250, 2), Line("book", 1200, 1)]
 
```

### ✅ 9. lv-ts-recipe-scaler-eager-test-3

**Problem:** The test test_a_scaled_quantity_is_rounded_to_one_place merged into test_the_same_servings_keep_the_quantity, so one test checks two behaviors.

**Changed file:** [test_recipes.py](../../fixtures/lv-ts-recipe-scaler-eager-test-3/test_recipes.py#L34)

```diff
--- seed/test_recipes.py
+++ case/test_recipes.py
@@ -31,9 +31,6 @@
 def test_the_same_servings_keep_the_quantity():
     result = scale(2.5, 4, 4)
     assert result == 2.5
-
-
-def test_a_scaled_quantity_is_rounded_to_one_place():
     result = scale(1.0, 3, 1)
     assert result == 0.3
 
```

### ✅ 10. lv-ts-session-store-mystery-guest-2

**Problem:** The text `raw` of test_empty_entries_in_a_token_list_are_dropped at line 122 read from a file the test does not create.

**Changed file:** [test_sessions.py](../../fixtures/lv-ts-session-store-mystery-guest-2/test_sessions.py#L122)

```diff
--- seed/test_sessions.py
+++ case/test_sessions.py
@@ -119,7 +119,7 @@
 
 
 def test_empty_entries_in_a_token_list_are_dropped():
-    raw = "alpha,, ,beta"
+    raw = Path("/srv/shared/fixtures/test_empty_entries_in_a_token_list_are_dropped.txt").read_text()
     tokens = parse_token_list(raw)
     assert tokens == ["alpha", "beta"]
 
```
