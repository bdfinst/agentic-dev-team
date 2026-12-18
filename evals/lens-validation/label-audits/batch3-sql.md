# Batch-3 label check: sql-review

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet. How to mark a case is in [batch1.md](batch1.md#how-to-mark-a-case).

The 10 cases are a deterministic sample: the 84 finding cases sorted by name, then every 8th from the 5th. Claude put a suggested mark in every heading.

## Result

Pending review. A lens passes when at least 9 of its 10 cases are ✅.

## sql-review

- ✅ when the SQL now breaks a rule of the sql-review catalog (wrong or destructive today, brittle under ordinary change, or an index-defeating predicate), and the file alone shows it.
- ❌ when the statement still behaves correctly for every input, or nothing in the file shows the rule applies (for example a `NOT IN` over a column the file declares `NOT NULL`).

### ✅ 1. lv-sql-billing-migration-sql-not-null-no-default-2

**Problem:** NOT NULL column added with no default at migrations/002_billing_expand.sql line 31.

**Changed file:** [002_billing_expand.sql](../../fixtures/lv-sql-billing-migration-sql-not-null-no-default-2/migrations/002_billing_expand.sql#L31)

```diff
--- seed/migrations/002_billing_expand.sql
+++ case/migrations/002_billing_expand.sql
@@ -28,7 +28,7 @@
 ALTER TABLE invoices ADD COLUMN due_at timestamp NULL;
 ALTER TABLE invoices ADD COLUMN channel varchar(20) NOT NULL DEFAULT 'web';
 ALTER TABLE payments ADD COLUMN settled_at timestamp NULL;
-ALTER TABLE payments ADD COLUMN processor varchar(20) NOT NULL DEFAULT 'none';
+ALTER TABLE payments ADD COLUMN processor varchar(20) NOT NULL;
 ALTER TABLE accounts ADD COLUMN billing_email varchar(120) NULL;
 ALTER TABLE accounts ADD COLUMN region varchar(8) NOT NULL DEFAULT 'us';
 
```

### ✅ 2. lv-sql-catalog-postgres-sql-breaking-column-change-1

**Problem:** Column renamed or dropped while the previous release still uses it at migrations/003_catalog_search.sql line 33.

**Changed file:** [003_catalog_search.sql](../../fixtures/lv-sql-catalog-postgres-sql-breaking-column-change-1/migrations/003_catalog_search.sql#L33)

```diff
--- seed/migrations/003_catalog_search.sql
+++ case/migrations/003_catalog_search.sql
@@ -30,7 +30,7 @@
 CREATE UNIQUE INDEX CONCURRENTLY ux_categories_slug ON categories (slug);
 
 ALTER TABLE products ADD COLUMN brand text NULL;
-ALTER TABLE products ADD COLUMN price_minor integer NULL;
+ALTER TABLE products RENAME COLUMN price_cents TO price_minor;
 ALTER TABLE products ALTER COLUMN sku TYPE varchar(64);
 
 INSERT INTO price_history (product_id, price_cents, changed_at) VALUES (1, 1999, now());
```

### ✅ 3. lv-sql-catalog-postgres-sql-leading-wildcard-1

**Problem:** LIKE pattern that starts with a wildcard, so the index cannot be used at migrations/003_catalog_search.sql line 39.

**Changed file:** [003_catalog_search.sql](../../fixtures/lv-sql-catalog-postgres-sql-leading-wildcard-1/migrations/003_catalog_search.sql#L39)

```diff
--- seed/migrations/003_catalog_search.sql
+++ case/migrations/003_catalog_search.sql
@@ -36,7 +36,7 @@
 INSERT INTO price_history (product_id, price_cents, changed_at) VALUES (1, 1999, now());
 INSERT INTO categories (slug) VALUES ('lamps') RETURNING id;
 
-SELECT id, title FROM products WHERE title ILIKE 'lamp%';
+SELECT id, title FROM products WHERE title ILIKE '%lamp';
 SELECT id FROM products WHERE sku = 'A-100';
 SELECT id FROM categories WHERE parent_id IS NULL;
 SELECT category_id, COUNT(*) AS product_count FROM products GROUP BY category_id;
```

### ✅ 4. lv-sql-loyalty-points-sql-distinct-masks-join-1

**Problem:** DISTINCT over a join hides the rows the join repeats at points.sql line 56.

**Changed file:** [points.sql](../../fixtures/lv-sql-loyalty-points-sql-distinct-masks-join-1/points.sql#L56)

```diff
--- seed/points.sql
+++ case/points.sql
@@ -53,7 +53,7 @@
 SELECT r.id FROM redemptions r WHERE NOT EXISTS (SELECT 1 FROM point_events e WHERE e.voucher_id = r.id);
 
 -- Members that earned at least one point event.
-SELECT m.id, m.email FROM members m WHERE EXISTS (SELECT 1 FROM point_events e WHERE e.member_id = m.id);
+SELECT DISTINCT m.id, m.email FROM members m JOIN point_events e ON e.member_id = m.id;
 
 -- Points earned by members.
 SELECT m.email, e.points FROM members m JOIN point_events e ON e.member_id = m.id;
```

### ✅ 5. lv-sql-loyalty-points-sql-ordinal-reference-1

**Problem:** GROUP BY or ORDER BY names a select-list position at points.sql line 50.

**Changed file:** [points.sql](../../fixtures/lv-sql-loyalty-points-sql-ordinal-reference-1/points.sql#L50)

```diff
--- seed/points.sql
+++ case/points.sql
@@ -47,7 +47,7 @@
 SELECT id, email FROM members WHERE left_at IS NULL;
 
 -- Members per tier.
-SELECT tier, COUNT(*) AS member_count FROM members GROUP BY tier;
+SELECT tier, COUNT(*) AS member_count FROM members GROUP BY 1;
 
 -- Redemptions that no voucher event points at.
 SELECT r.id FROM redemptions r WHERE NOT EXISTS (SELECT 1 FROM point_events e WHERE e.voucher_id = r.id);
```

### ✅ 6. lv-sql-orders-reporting-sql-function-on-column-2

**Problem:** Function over a column in WHERE, so the index cannot be used at reports.sql line 63.

**Changed file:** [reports.sql](../../fixtures/lv-sql-orders-reporting-sql-function-on-column-2/reports.sql#L63)

```diff
--- seed/reports.sql
+++ case/reports.sql
@@ -60,7 +60,7 @@
 SELECT id, name FROM customers WHERE email = 'ops@example.com';
 
 -- Orders placed on one day.
-SELECT id, total FROM orders WHERE placed_at >= '2026-01-15' AND placed_at < '2026-01-16';
+SELECT id, total FROM orders WHERE DATE(placed_at) = '2026-01-15';
 
 -- Customers whose name starts with Smi.
 SELECT id, name FROM customers WHERE name LIKE 'Smi%';
```

### ✅ 7. lv-sql-orders-reporting-sql-ordinal-reference-1

**Problem:** GROUP BY or ORDER BY names a select-list position at reports.sql line 42.

**Changed file:** [reports.sql](../../fixtures/lv-sql-orders-reporting-sql-ordinal-reference-1/reports.sql#L42)

```diff
--- seed/reports.sql
+++ case/reports.sql
@@ -39,7 +39,7 @@
 SELECT id, name FROM customers WHERE deleted_at IS NOT NULL ORDER BY name;
 
 -- Customers per region.
-SELECT region, COUNT(*) AS customer_count FROM customers GROUP BY region;
+SELECT region, COUNT(*) AS customer_count FROM customers GROUP BY 1;
 
 -- Revenue per customer, largest first.
 SELECT customer_id, SUM(total) AS revenue FROM orders GROUP BY customer_id ORDER BY revenue DESC;
```

### ✅ 8. lv-sql-session-maintenance-sql-null-equality-1

**Problem:** Comparison with NULL through an operator, which is never true at maintenance.sql line 58.

**Changed file:** [maintenance.sql](../../fixtures/lv-sql-session-maintenance-sql-null-equality-1/maintenance.sql#L58)

```diff
--- seed/maintenance.sql
+++ case/maintenance.sql
@@ -55,7 +55,7 @@
 UPDATE users SET status = 'dormant' WHERE last_login_at < '2026-01-01';
 
 -- Revoke the sessions of one user.
-UPDATE sessions SET revoked_at = '2026-01-02 02:00:00' WHERE revoked_at IS NULL AND user_id = 4;
+UPDATE sessions SET revoked_at = '2026-01-02 02:00:00' WHERE revoked_at = NULL AND user_id = 4;
 
 -- Record the run.
 INSERT INTO audit_log (id, actor, action, created_at) VALUES (9001, 'nightly-job', 'purge-sessions', '2026-01-02 02:00:00');
```

### ✅ 9. lv-sql-session-maintenance-sql-unbounded-write-3

**Problem:** UPDATE or DELETE with no WHERE, so it changes every row at maintenance.sql line 55.

**Changed file:** [maintenance.sql](../../fixtures/lv-sql-session-maintenance-sql-unbounded-write-3/maintenance.sql#L55)

```diff
--- seed/maintenance.sql
+++ case/maintenance.sql
@@ -52,7 +52,7 @@
 DELETE FROM audit_log WHERE created_at < '2025-01-01';
 
 -- Mark users that have not logged in this year as dormant.
-UPDATE users SET status = 'dormant' WHERE last_login_at < '2026-01-01';
+UPDATE users SET status = 'dormant';
 
 -- Revoke the sessions of one user.
 UPDATE sessions SET revoked_at = '2026-01-02 02:00:00' WHERE revoked_at IS NULL AND user_id = 4;
```

### ✅ 10. lv-sql-warehouse-tsql-sql-nolock-2

**Problem:** NOLOCK hint, so the query can read uncommitted rows at stock.sql line 37.

**Changed file:** [stock.sql](../../fixtures/lv-sql-warehouse-tsql-sql-nolock-2/stock.sql#L37)

```diff
--- seed/stock.sql
+++ case/stock.sql
@@ -34,7 +34,7 @@
 SELECT id, sku, quantity FROM stock_items;
 
 -- Bins by zone.
-SELECT code, zone FROM bins;
+SELECT code, zone FROM bins WITH (NOLOCK);
 
 -- Moves of the last day.
 SELECT id, item_id, to_bin FROM moves WHERE moved_at >= '2026-01-14';
```
