# Batch-2 label check: refactor-opportunity-review
Each case is a clean Python module with one refactoring opportunity added on purpose. You are checking that **the added change is a real opportunity**. You are not grading a reviewer, because no review has run yet.

## How to mark a case

1. Read **Problem**, then the diff. Red is the original line and green is the changed line.
2. Ask: **if I saw only the changed version, would I want a reviewer to flag this as a refactoring opportunity?** The reviewer sees the whole changed module, never the original or the diff.
3. A suggested mark is in every heading. Change each one you disagree with: ✅ real opportunity, ❌ harmless or not visible from the file (say why), ❓ not sure.

✅ when the module now has something `refactor-opportunity-review.md` names: a rule written twice, a helper bypassed, a hand-written loop for a built-in, dead code, or deep nesting. ❌ when the changed module is as clean as before.

A lens passes when at least 9 of its 10 cases are ✅.

The sample is the first 10 case names ordered by `sha256("batch2-refactor:" + name)`, so a rerun picks the same cases.

## Result

Claude suggested every mark. Awaiting human confirmation.

## refactor-opportunity-review

### ✅ 1. lv-ro-coupon-engine-ro-reinvented-minmax-1

**Problem:** A hand-written scan computes what min() or max() computes at coupons.py line 59.

**Changed file:** [coupons.py](../../fixtures/lv-ro-coupon-engine-ro-reinvented-minmax-1/coupons.py#L59)

```diff
--- seed/coupons.py
+++ case/coupons.py
@@ -56,7 +56,11 @@
 
 
 def cheapest_unit_cents(lines: list[Line]) -> int:
-    return min(line.price_cents for line in lines)
+    cheapest = lines[0].price_cents
+    for line in lines:
+        if line.price_cents < cheapest:
+            cheapest = line.price_cents
+    return cheapest
 
 
 def priciest_unit_cents(lines: list[Line]) -> int:
```

### ✅ 2. lv-ro-gradebook-ro-dead-unreachable-1

**Problem:** A statement follows a return, so it can never run at gradebook.py line 41.

**Changed file:** [gradebook.py](../../fixtures/lv-ro-gradebook-ro-dead-unreachable-1/gradebook.py#L41)

```diff
--- seed/gradebook.py
+++ case/gradebook.py
@@ -38,6 +38,7 @@
     weights = sum(s.weight for s in student.submissions)
     earned = sum(submission_percent(s) * s.weight for s in student.submissions)
     return earned / weights
+    weights = 0.0
 
 
 def passes(percent_score: float, absences: int) -> bool:
```

### ✅ 3. lv-ro-gradebook-ro-rule-duplicated-3

**Problem:** A business rule that a helper already holds is written out again at gradebook.py line 112.

**Changed file:** [gradebook.py](../../fixtures/lv-ro-gradebook-ro-rule-duplicated-3/gradebook.py#L112)

```diff
--- seed/gradebook.py
+++ case/gradebook.py
@@ -109,7 +109,7 @@
 
 def transcript_line(student: Student) -> str:
     score = weighted_percent(student)
-    status = "pass" if passes(score, student.absences) else "fail"
+    status = "pass" if (score >= PASS_PERCENT and student.absences <= MAX_ABSENCES) else "fail"
     return f"{display_name(student.name):<20}{score:6.1f} {letter_grade(score)} {status}"
 
 
```

### ✅ 4. lv-ro-booking-slots-ro-dead-unused-variable-1

**Problem:** A variable is assigned and never read at slots.py line 93.

**Changed file:** [slots.py](../../fixtures/lv-ro-booking-slots-ro-dead-unused-variable-1/slots.py#L93)

```diff
--- seed/slots.py
+++ case/slots.py
@@ -90,6 +90,7 @@
 
 def free_gaps(bookings: list[Booking]) -> list[tuple[int, int]]:
     gaps = []
+    slots_seen = 0
     cursor = DAY_START_MIN
     for booking in sorted(active_bookings(bookings), key=lambda b: b.start_min):
         if booking.start_min - cursor >= SLOT_MIN:
```

### ✅ 5. lv-ro-coupon-engine-ro-rule-duplicated-2

**Problem:** A business rule that a helper already holds is written out again at coupons.py line 109.

**Changed file:** [coupons.py](../../fixtures/lv-ro-coupon-engine-ro-rule-duplicated-2/coupons.py#L109)

```diff
--- seed/coupons.py
+++ case/coupons.py
@@ -106,7 +106,7 @@
 
 
 def explain(coupon: Coupon, lines: list[Line], today: date) -> str:
-    if not is_live(coupon, today):
+    if not coupon.starts <= today <= coupon.ends:
         return f"{code_key(coupon.code)} is not valid today"
     if not meets_minimum(coupon, basket_cents(lines)):
         return f"{code_key(coupon.code)} needs a larger basket"
```

### ✅ 6. lv-ro-fleet-service-ro-rule-duplicated-1

**Problem:** A business rule that a helper already holds is written out again at fleet.py line 58.

**Changed file:** [fleet.py](../../fixtures/lv-ro-fleet-service-ro-rule-duplicated-1/fleet.py#L58)

```diff
--- seed/fleet.py
+++ case/fleet.py
@@ -55,7 +55,7 @@
 
 
 def due_now(fleet: list[Vehicle], today: date) -> list[Vehicle]:
-    return [v for v in fleet if service_due(v, today)]
+    return [v for v in fleet if km_since_service(v) >= SERVICE_KM or days_since_service(v, today) >= SERVICE_DAYS]
 
 
 def due_soon(fleet: list[Vehicle], today: date) -> list[Vehicle]:
```

### ✅ 7. lv-ro-stock-restock-ro-dead-unreachable-1

**Problem:** A statement follows a return, so it can never run at restock.py line 46.

**Changed file:** [restock.py](../../fixtures/lv-ro-stock-restock-ro-dead-unreachable-1/restock.py#L46)

```diff
--- seed/restock.py
+++ case/restock.py
@@ -43,6 +43,7 @@
     case = CASE_SIZES.get(line.sku.split("-")[0], 1)
     rounded = -(-wanted // case) * case
     return min(rounded, MAX_ORDER_UNITS)
+    rounded = 0
 
 
 def total_on_hand(lines: list[StockLine]) -> int:
```

### ✅ 8. lv-ro-stock-restock-ro-reinvented-any-all-2

**Problem:** A hand-written loop with an early return computes what any() or all() computes at restock.py line 73.

**Changed file:** [restock.py](../../fixtures/lv-ro-stock-restock-ro-reinvented-any-all-2/restock.py#L73)

```diff
--- seed/restock.py
+++ case/restock.py
@@ -70,7 +70,10 @@
 
 
 def all_stocked(lines: list[StockLine]) -> bool:
-    return all(line.on_hand > 0 for line in lines)
+    for line in lines:
+        if line.on_hand <= 0:
+            return False
+    return True
 
 
 def low_lines(lines: list[StockLine]) -> list[StockLine]:
```

### ✅ 9. lv-ro-coupon-engine-ro-rule-duplicated-1

**Problem:** A business rule that a helper already holds is written out again at coupons.py line 93.

**Changed file:** [coupons.py](../../fixtures/lv-ro-coupon-engine-ro-rule-duplicated-1/coupons.py#L93)

```diff
--- seed/coupons.py
+++ case/coupons.py
@@ -90,7 +90,7 @@
 
 def usable(coupons: list[Coupon], lines: list[Line], today: date) -> list[Coupon]:
     total = basket_cents(lines)
-    return [c for c in coupons if is_live(c, today) and meets_minimum(c, total)]
+    return [c for c in coupons if c.starts <= today <= c.ends and total >= c.min_basket_cents]
 
 
 def apply_coupons(coupons: list[Coupon], lines: list[Line], today: date) -> int:
```

### ✅ 10. lv-ro-booking-slots-ro-reinvented-sum-2

**Problem:** A hand-written accumulator loop computes what sum() computes at slots.py line 54.

**Changed file:** [slots.py](../../fixtures/lv-ro-booking-slots-ro-reinvented-sum-2/slots.py#L54)

```diff
--- seed/slots.py
+++ case/slots.py
@@ -51,7 +51,11 @@
 
 
 def cancelled_minutes(bookings: list[Booking]) -> int:
-    return sum(booking.length_min for booking in bookings if booking.cancelled)
+    total = 0
+    for booking in bookings:
+        if booking.cancelled:
+            total += booking.length_min
+    return total
 
 
 def first_start(bookings: list[Booking]) -> int:
```
