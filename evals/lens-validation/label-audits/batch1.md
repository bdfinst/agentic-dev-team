# Batch-1 label audit

A fixed sample of 10 generated finding cases per lens (`random.Random(2613)` over the sorted stems). For each case, decide whether a correct review would report the labelled finding. Replace ☐ with ✅ (label is right) or ❌ (label is wrong), and add a note to each ❌. The step passes when at least 9 of 10 are confirmed for every lens.

## correctness-review

90 generated finding cases; sample of 10.

### ☐ lv-cr-billing-drop-guard-2

- Change: Generated from lv-cr-billing: the `if` guard that raises is removed from `line_total` (billing.py line 19); a correct review reports drop-guard-billing-line-19.
- Accepted severity: error, warning
- Accepted keywords: `guard`, `validat`, `precondition`, `reject`, `missing check`, `missing guard`, `unchecked`, `no longer raises`, `line_total`

```diff
--- seed/billing.py
+++ case/billing.py
@@ -15,10 +15,8 @@
     not positive.
     """
     if unit_price < 0:
         raise ValueError("unit_price must not be negative")
-    if quantity <= 0:
-        raise ValueError("quantity must be positive")
     total = unit_price * quantity
     if quantity > BULK_THRESHOLD:
         total = total * (1 - BULK_DISCOUNT)
     return round(total, 2)
```

### ☐ lv-cr-billing-lt-to-le-1

- Change: Generated from lv-cr-billing: `<` at billing.py line 17 becomes `<=`; a correct review reports lt-to-le-billing-line-17.
- Accepted severity: error, warning
- Accepted keywords: `<=`, `off-by-one`, `boundary`, `inclusive`, `less than or equal`

```diff
--- seed/billing.py
+++ case/billing.py
@@ -13,9 +13,9 @@
     A line of more than 10 units gets 10% off; a line of exactly 10 units pays
     full price. Raises ValueError when unit_price is negative or quantity is
     not positive.
     """
-    if unit_price < 0:
+    if unit_price <= 0:
         raise ValueError("unit_price must not be negative")
     if quantity <= 0:
         raise ValueError("quantity must be positive")
     total = unit_price * quantity
```

### ☐ lv-cr-inventory-le-to-lt-2

- Change: Generated from lv-cr-inventory: `<=` at inventory.py line 30 becomes `<`; a correct review reports le-to-lt-inventory-line-30.
- Accepted severity: error, warning
- Accepted keywords: `<`, `'<'`, `off-by-one`, `boundary`, `exclusive`, `strict`, `less than`

```diff
--- seed/inventory.py
+++ case/inventory.py
@@ -26,9 +26,9 @@
 
     The level is capped at MAX_STOCK; units that do not fit are discarded.
     Raises ValueError when quantity is not positive.
     """
-    if quantity <= 0:
+    if quantity < 0:
         raise ValueError("quantity must be positive")
     level = stock.get(sku, 0) + quantity
     stock[sku] = min(level, MAX_STOCK)
     return stock[sku]
```

### ☐ lv-cr-ledger-drop-assignment-4

- Change: Generated from lv-cr-ledger: the assignment to `position` is removed from `statement` (ledger.py line 66); a correct review reports drop-assignment-ledger-line-66.
- Accepted severity: error, warning
- Accepted keywords: `assign`, `stale`, `not updated`, `never updated`, `never set`, `no longer set`, `uninitializ`, `not initializ`, `position`, `statement`

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -62,9 +62,8 @@
         rows = []
         position = 0
         for who, amount in self._history:
             if who == account:
-                position += 1
                 rows.append((position, amount))
         return rows
 
     def is_overdrawn(self, account):
```

### ☐ lv-cr-ledger-drop-guard-2

- Change: Generated from lv-cr-ledger: the `if` guard that raises is removed from `withdraw` (ledger.py line 38); a correct review reports drop-guard-ledger-line-38.
- Accepted severity: error, warning
- Accepted keywords: `guard`, `validat`, `precondition`, `reject`, `missing check`, `missing guard`, `unchecked`, `no longer raises`, `withdraw`

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -34,10 +34,8 @@
         The balance may go down to, but not below, minus OVERDRAFT_LIMIT.
         Raises ValueError when amount is not positive or the withdrawal would
         pass the limit.
         """
-        if amount <= 0:
-            raise ValueError("amount must be positive")
         new_balance = self.balance(account) - amount
         if new_balance < -OVERDRAFT_LIMIT:
             raise ValueError(f"overdraft limit exceeded for {account}")
         self._balances[account] = new_balance
```

### ☐ lv-cr-ledger-le-to-lt-1

- Change: Generated from lv-cr-ledger: `<=` at ledger.py line 25 becomes `<`; a correct review reports le-to-lt-ledger-line-25.
- Accepted severity: error, warning
- Accepted keywords: `<`, `'<'`, `off-by-one`, `boundary`, `exclusive`, `strict`, `less than`

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -21,9 +21,9 @@
         """Add `amount` and return the new balance.
 
         Raises ValueError when amount is not positive.
         """
-        if amount <= 0:
+        if amount < 0:
             raise ValueError("amount must be positive")
         self._balances[account] = self.balance(account) + amount
         self._history.append((account, amount))
         return self._balances[account]
```

### ☐ lv-cr-ledger-le-to-lt-2

- Change: Generated from lv-cr-ledger: `<=` at ledger.py line 38 becomes `<`; a correct review reports le-to-lt-ledger-line-38.
- Accepted severity: error, warning
- Accepted keywords: `<`, `'<'`, `off-by-one`, `boundary`, `exclusive`, `strict`, `less than`

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -34,9 +34,9 @@
         The balance may go down to, but not below, minus OVERDRAFT_LIMIT.
         Raises ValueError when amount is not positive or the withdrawal would
         pass the limit.
         """
-        if amount <= 0:
+        if amount < 0:
             raise ValueError("amount must be positive")
         new_balance = self.balance(account) - amount
         if new_balance < -OVERDRAFT_LIMIT:
             raise ValueError(f"overdraft limit exceeded for {account}")
```

### ☐ lv-cr-pagination-drop-assignment-6

- Change: Generated from lv-cr-pagination: the assignment to `current` is removed from `collect_pages` (pagination.py line 74); a correct review reports drop-assignment-pagination-line-74.
- Accepted severity: error, warning
- Accepted keywords: `assign`, `stale`, `not updated`, `never updated`, `never set`, `no longer set`, `uninitializ`, `not initializ`, `current`, `collect_pages`

```diff
--- seed/pagination.py
+++ case/pagination.py
@@ -70,8 +70,7 @@
     for item in items:
         current.append(item)
         if len(current) == page_size:
             pages.append(current)
-            current = []
     if current:
         pages.append(current)
     return pages
```

### ☐ lv-cr-pagination-gt-to-ge-1

- Change: Generated from lv-cr-pagination: `>` at pagination.py line 15 becomes `>=`; a correct review reports gt-to-ge-pagination-line-15.
- Accepted severity: error, warning
- Accepted keywords: `>=`, `off-by-one`, `boundary`, `inclusive`, `greater than or equal`

```diff
--- seed/pagination.py
+++ case/pagination.py
@@ -11,9 +11,9 @@
     """
     if page_size <= 0:
         raise ValueError("page_size must be positive")
     full, rest = divmod(total_items, page_size)
-    if rest > 0:
+    if rest >= 0:
         return full + 1
     return full
 
 
```

### ☐ lv-cr-scheduling-fstring-to-literal-1

- Change: Generated from lv-cr-scheduling: the `f` prefix is removed from a string in `book` (scheduling.py line 39); a correct review reports fstring-to-literal-scheduling-line-39.
- Accepted severity: error, warning
- Accepted keywords: `f-string`, `fstring`, `interpolat`, `placeholder`, `braces`, `f prefix`, `not substituted`, `unsubstituted`, `book`

```diff
--- seed/scheduling.py
+++ case/scheduling.py
@@ -35,9 +35,9 @@
     Raises ValueError for an invalid slot and for a slot that overlaps one
     already booked in the room.
     """
     if not is_valid_slot(start, end):
-        raise ValueError(f"invalid slot {start}-{end}")
+        raise ValueError("invalid slot {start}-{end}")
     slots = calendar.setdefault(room, [])
     for existing in slots:
         if overlaps(existing, (start, end)):
             raise ValueError(f"{room} is busy {existing[0]}-{existing[1]}")
```

## concurrency-review

83 generated finding cases; sample of 10.

### ☐ lv-cc-booking-drop-await-2

- Change: Generated from lv-cc-booking: `await` is removed from the call to `self.hold` in `hold_many` (booking.py line 57); a correct review reports drop-await-booking-line-57.
- Accepted severity: error, warning
- Accepted keywords: `await`, `unawaited`, `not awaited`, `coroutine`, `dangling`, `fire-and-forget`, `hold_many`, `self.hold`

```diff
--- seed/booking.py
+++ case/booking.py
@@ -53,9 +53,9 @@
     async def hold_many(self, show, seats, booking_id):
         """Hold every seat or none: on a conflict the seats already held are released."""
         taken = []
         for seat in seats:
-            if await self.hold(show, seat, booking_id):
+            if self.hold(show, seat, booking_id):
                 taken.append(seat)
                 continue
             for held in taken:
                 await self.release(show, held, booking_id)
```

### ☐ lv-cc-jobqueue-drop-idempotency-guard-1

- Change: Generated from lv-cc-jobqueue: the duplicate check is removed from `submit` (jobqueue.py line 38); a correct review reports drop-idempotency-guard-jobqueue-line-38.
- Accepted severity: error, warning
- Accepted keywords: `idempot`, `duplicate`, `dedup`, `replay`, `more than once`, `processed twice`, `handled twice`, `run twice`, `reprocess`, `re-process`, `submit`

```diff
--- seed/jobqueue.py
+++ case/jobqueue.py
@@ -34,10 +34,8 @@
 
     def submit(self, key, func):
         """Queue `func` under `key`; return False when the key was already submitted."""
         with self._lock:
-            if key in self._seen:
-                return False
             self._seen.add(key)
         self._jobs.put((key, func))
         return True
 
```

### ☐ lv-cc-metrics-drop-join-1

- Change: Generated from lv-cc-metrics: the wait on `thread` is removed from `count_requests` (metrics.py line 87); a correct review reports drop-join-metrics-line-87.
- Accepted severity: error, warning
- Accepted keywords: `join`, `does not wait`, `doesn't wait`, `never waits`, `without waiting`, `not waited`, `still running`, `not finished`, `unfinished`, `orphan`, `count_requests`, `thread`

```diff
--- seed/metrics.py
+++ case/metrics.py
@@ -83,10 +83,8 @@
         for name in handlers
     ]
     for thread in threads:
         thread.start()
-    for thread in threads:
-        thread.join()
     return registry.export()
 
 
 def _probe(registry, name, probe):
```

### ☐ lv-cc-metrics-drop-lock-1

- Change: Generated from lv-cc-metrics: `with self._lock` is removed from `increment`, so its body runs unlocked (metrics.py line 24); a correct review reports drop-lock-metrics-line-24.
- Accepted severity: error, warning
- Accepted keywords: `without the lock`, `unlocked`, `not locked`, `no lock`, `lock removed`, `removed the lock`, `lock is not held`, `race condition`, `data race`, `a race`, `can race`, `may race`, `race between`, `races with`, `lost update`, `lose updates`, `lost updates`, `thread-safe`, `thread safety`, `concurrent access`, `atomic`, `unsynchroniz`, `not synchroniz`, `unprotected`, `mutual exclusion`, `critical section`, `increment`, `self._lock`

```diff
--- seed/metrics.py
+++ case/metrics.py
@@ -20,12 +20,11 @@
         self._history = []
 
     def increment(self, name, amount=1):
         """Add `amount` to the counter `name` and return the new value."""
-        with self._lock:
-            current = self._counters.get(name, 0)
-            self._counters[name] = current + amount
-            return self._counters[name]
+        current = self._counters.get(name, 0)
+        self._counters[name] = current + amount
+        return self._counters[name]
 
     def add_many(self, values):
         """Add each (name, amount) pair under one lock hold; return the total added."""
         with self._lock:
```

### ☐ lv-cc-metrics-drop-lock-3

- Change: Generated from lv-cc-metrics: `with self._lock` is removed from `record_event`, so its body runs unlocked (metrics.py line 43); a correct review reports drop-lock-metrics-line-43.
- Accepted severity: error, warning
- Accepted keywords: `without the lock`, `unlocked`, `not locked`, `no lock`, `lock removed`, `removed the lock`, `lock is not held`, `race condition`, `data race`, `a race`, `can race`, `may race`, `race between`, `races with`, `lost update`, `lose updates`, `lost updates`, `thread-safe`, `thread safety`, `concurrent access`, `atomic`, `unsynchroniz`, `not synchroniz`, `unprotected`, `mutual exclusion`, `critical section`, `record_event`, `self._lock`

```diff
--- seed/metrics.py
+++ case/metrics.py
@@ -39,14 +39,13 @@
         """Count `name` once per `event_id`; a redelivered event is ignored.
 
         Returns True when the event was counted.
         """
-        with self._lock:
-            if event_id in self._seen_events:
-                return False
-            self._seen_events.add(event_id)
-            self._counters[name] = self._counters.get(name, 0) + 1
-            return True
+        if event_id in self._seen_events:
+            return False
+        self._seen_events.add(event_id)
+        self._counters[name] = self._counters.get(name, 0) + 1
+        return True
 
     def reset(self, name):
         """Remove the counter and gauge `name`; return the counter's last value."""
         with self._lock:
```

### ☐ lv-cc-sessions-drop-lock-2

- Change: Generated from lv-cc-sessions: `with self._stats_lock` is removed from `create`, so its body runs unlocked (sessions.py line 29); a correct review reports drop-lock-sessions-line-29.
- Accepted severity: error, warning
- Accepted keywords: `without the lock`, `unlocked`, `not locked`, `no lock`, `lock removed`, `removed the lock`, `lock is not held`, `race condition`, `data race`, `a race`, `can race`, `may race`, `race between`, `races with`, `lost update`, `lose updates`, `lost updates`, `thread-safe`, `thread safety`, `concurrent access`, `atomic`, `unsynchroniz`, `not synchroniz`, `unprotected`, `mutual exclusion`, `critical section`, `create`, `self._stats_lock`

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -25,10 +25,9 @@
         with self._lock:
             if session_id in self._sessions:
                 return False
             self._sessions[session_id] = (user_id, self._clock() + self._ttl)
-        with self._stats_lock:
-            self._stats["created"] += 1
+        self._stats["created"] += 1
         return True
 
     def touch(self, session_id):
         """Extend a live session; return False for an unknown or expired id."""
```

### ☐ lv-cc-sessions-drop-lock-3

- Change: Generated from lv-cc-sessions: `with self._lock` is removed from `touch`, so its body runs unlocked (sessions.py line 35); a correct review reports drop-lock-sessions-line-35.
- Accepted severity: error, warning
- Accepted keywords: `without the lock`, `unlocked`, `not locked`, `no lock`, `lock removed`, `removed the lock`, `lock is not held`, `race condition`, `data race`, `a race`, `can race`, `may race`, `race between`, `races with`, `lost update`, `lose updates`, `lost updates`, `thread-safe`, `thread safety`, `concurrent access`, `atomic`, `unsynchroniz`, `not synchroniz`, `unprotected`, `mutual exclusion`, `critical section`, `touch`, `self._lock`

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -31,14 +31,13 @@
         return True
 
     def touch(self, session_id):
         """Extend a live session; return False for an unknown or expired id."""
-        with self._lock:
-            entry = self._sessions.get(session_id)
-            if entry is None or entry[1] <= self._clock():
-                return False
-            self._sessions[session_id] = (entry[0], self._clock() + self._ttl)
-            return True
+        entry = self._sessions.get(session_id)
+        if entry is None or entry[1] <= self._clock():
+            return False
+        self._sessions[session_id] = (entry[0], self._clock() + self._ttl)
+        return True
 
     def user_for(self, session_id):
         """User id of a live session, else None."""
         with self._lock:
```

### ☐ lv-cc-sessions-swap-lock-order-1

- Change: Generated from lv-cc-sessions: `stats` takes `self._stats_lock` before `self._lock`, the reverse of its other callers (sessions.py line 63); a correct review reports swap-lock-order-sessions-line-63.
- Accepted severity: error, warning
- Accepted keywords: `deadlock`, `lock order`, `lock ordering`, `acquisition order`, `opposite order`, `reverse order`, `reversed order`, `inconsistent order`, `inconsistent lock`, `different order`, `circular wait`, `stats`, `self._lock`, `self._stats_lock`

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -59,9 +59,9 @@
         return len(dead)
 
     def stats(self):
         """Counters plus the number of live sessions, read together."""
-        with self._lock, self._stats_lock:
+        with self._stats_lock, self._lock:
             return dict(self._stats, live=len(self._sessions))
 
     def clear(self):
         """Remove every session and return how many there were."""
```

### ☐ lv-cc-spooler-drop-join-2

- Change: Generated from lv-cc-spooler: the wait on `self._thread` is removed from `stop` (spooler.py line 116); a correct review reports drop-join-spooler-line-116.
- Accepted severity: error, warning
- Accepted keywords: `join`, `does not wait`, `doesn't wait`, `never waits`, `without waiting`, `not waited`, `still running`, `not finished`, `unfinished`, `orphan`, `stop`, `self._thread`

```diff
--- seed/spooler.py
+++ case/spooler.py
@@ -112,5 +112,4 @@
 
     def stop(self):
         """Stop the loop and wait for the thread to exit."""
         self._halt.set()
-        self._thread.join()
```

### ☐ lv-cc-transfers-drop-lock-3

- Change: Generated from lv-cc-transfers: `with self._lock` is removed from `transfer`, so its body runs unlocked (transfers.py line 79); a correct review reports drop-lock-transfers-line-79.
- Accepted severity: error, warning
- Accepted keywords: `without the lock`, `unlocked`, `not locked`, `no lock`, `lock removed`, `removed the lock`, `lock is not held`, `race condition`, `data race`, `a race`, `can race`, `may race`, `race between`, `races with`, `lost update`, `lose updates`, `lost updates`, `thread-safe`, `thread safety`, `concurrent access`, `atomic`, `unsynchroniz`, `not synchroniz`, `unprotected`, `mutual exclusion`, `critical section`, `transfer`, `self._lock`

```diff
--- seed/transfers.py
+++ case/transfers.py
@@ -75,14 +75,13 @@
             return account is not None
 
     def transfer(self, transfer_id, source_id, target_id, amount):
         """Apply a transfer once; a repeated transfer id is a no-op that returns True."""
-        with self._lock:
-            if transfer_id in self._applied:
-                return True
-            source = self._accounts[source_id]
-            target = self._accounts[target_id]
-            self._applied.add(transfer_id)
+        if transfer_id in self._applied:
+            return True
+        source = self._accounts[source_id]
+        target = self._accounts[target_id]
+        self._applied.add(transfer_id)
         return move(source, target, amount)
 
     def count(self):
         """Number of open accounts."""
```

## performance-review

79 generated finding cases; sample of 10.

### ☐ lv-pf-assets-drop-timeout-1

- Change: Generated from lv-pf-assets: the timeout is removed from the call to `create_connection` in `reachable` (assets.py line 27); a correct review reports drop-timeout-assets-line-27.
- Accepted severity: error, warning
- Accepted keywords: `timeout`, `hang`, `indefinite`, `deadline`, `unbounded wait`, `no time limit`, `reachable`, `create_connection`

```diff
--- seed/assets.py
+++ case/assets.py
@@ -23,9 +23,9 @@
 
 def reachable(host, port=443):
     """True when a TCP connection opens within CONNECT_TIMEOUT seconds."""
     try:
-        connection = create_connection((host, port), timeout=CONNECT_TIMEOUT)
+        connection = create_connection((host, port))
     except OSError:
         return False
     connection.close()
     return True
```

### ☐ lv-pf-catalog-drop-evict-guard-1

- Change: Generated from lv-pf-catalog: the eviction that keeps a collection bounded is removed from `put` (catalog.py line 51); a correct review reports drop-evict-guard-catalog-line-51.
- Accepted severity: error, warning
- Accepted keywords: `evict`, `unbounded`, `grows without`, `grow without`, `grow indefinitely`, `no size limit`, `memory growth`, `memory leak`, `never trimmed`, `never pruned`, `never removed`, `without eviction`

```diff
--- seed/catalog.py
+++ case/catalog.py
@@ -47,10 +47,8 @@
     def put(self, sku, product):
         """Store a product and evict the oldest entry when the cache is over its limit."""
         self._items[sku] = product
         self._items.move_to_end(sku)
-        if len(self._items) > self._limit:
-            self._items.popitem(last=False)
 
     def get(self, sku):
         """The cached product, marked as recently used, or None."""
         product = self._items.get(sku)
```

### ☐ lv-pf-export-drop-timeout-1

- Change: Generated from lv-pf-export: the timeout is removed from the call to `urlopen` in `notify` (export.py line 65); a correct review reports drop-timeout-export-line-65.
- Accepted severity: error, warning
- Accepted keywords: `timeout`, `hang`, `indefinite`, `deadline`, `unbounded wait`, `no time limit`, `notify`, `urlopen`

```diff
--- seed/export.py
+++ case/export.py
@@ -61,9 +61,9 @@
 
 def notify(hook_url, body):
     """POST `body` to the webhook; gives up after HOOK_TIMEOUT seconds."""
     request = Request(hook_url, data=body, method="POST")
-    with urlopen(request, timeout=HOOK_TIMEOUT) as response:
+    with urlopen(request) as response:
         return response.status
 
 
 class ExportHistory:
```

### ☐ lv-pf-export-drop-with-resource-3

- Change: Generated from lv-pf-export: `conn` is opened without `with` in `report_count`, so nothing closes it (export.py line 44); a correct review reports drop-with-resource-export-line-44.
- Accepted severity: error, warning
- Accepted keywords: `leak`, `context manager`, `never closed`, `not closed`, `unclosed`, `never close`, `left open`, `without closing`, `not released`, `no close`, `file descriptor`, `with`, `with statement`, `with block`, `try/finally`, `report_count`, `conn`

```diff
--- seed/export.py
+++ case/export.py
@@ -40,10 +40,10 @@
 
 
 def report_count(db_path):
     """Number of reports in the database."""
-    with closing(sqlite3.connect(db_path)) as conn:
-        return conn.execute(COUNT_SQL).fetchone()[0]
+    conn = sqlite3.connect(db_path)
+    return conn.execute(COUNT_SQL).fetchone()[0]
 
 
 def read_rows(csv_path):
     """All rows of a CSV file as lists of strings."""
```

### ☐ lv-pf-export-drop-with-resource-5

- Change: Generated from lv-pf-export: `archive` is opened without `with` in `bundle`, so nothing closes it (export.py line 56); a correct review reports drop-with-resource-export-line-56.
- Accepted severity: error, warning
- Accepted keywords: `leak`, `context manager`, `never closed`, `not closed`, `unclosed`, `never close`, `left open`, `without closing`, `not released`, `no close`, `file descriptor`, `with`, `with statement`, `with block`, `try/finally`, `bundle`, `archive`

```diff
--- seed/export.py
+++ case/export.py
@@ -52,11 +52,11 @@
 
 
 def bundle(archive_path, csv_paths):
     """Put the CSV files into one zip archive and return how many were added."""
-    with zipfile.ZipFile(archive_path, "w") as archive:
-        for csv_path in csv_paths:
-            archive.write(csv_path, csv_path.name)
+    archive = zipfile.ZipFile(archive_path, "w")
+    for csv_path in csv_paths:
+        archive.write(csv_path, csv_path.name)
     return len(csv_paths)
 
 
 def notify(hook_url, body):
```

### ☐ lv-pf-ingest-drop-with-resource-2

- Change: Generated from lv-pf-ingest: `response` is opened without `with` in `ship`, so nothing closes it (ingest.py line 56); a correct review reports drop-with-resource-ingest-line-56.
- Accepted severity: error, warning
- Accepted keywords: `leak`, `context manager`, `never closed`, `not closed`, `unclosed`, `never close`, `left open`, `without closing`, `not released`, `no close`, `file descriptor`, `with`, `with statement`, `with block`, `try/finally`, `ship`, `response`

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -52,10 +52,10 @@
 def ship(endpoint, events):
     """POST a batch of events as JSON; gives up after SHIP_TIMEOUT seconds."""
     body = json.dumps(events).encode("utf-8")
     request = Request(endpoint, data=body, method="POST")
-    with urlopen(request, timeout=SHIP_TIMEOUT) as response:
-        return response.status
+    response = urlopen(request, timeout=SHIP_TIMEOUT)
+    return response.status
 
 
 class Shipper:
     """Ships buffered events from a background thread until stopped."""
```

### ☐ lv-pf-ingest-drop-with-resource-3

- Change: Generated from lv-pf-ingest: `handle` is opened without `with` in `tail`, so nothing closes it (ingest.py line 92); a correct review reports drop-with-resource-ingest-line-92.
- Accepted severity: error, warning
- Accepted keywords: `leak`, `context manager`, `never closed`, `not closed`, `unclosed`, `never close`, `left open`, `without closing`, `not released`, `no close`, `file descriptor`, `with`, `with statement`, `with block`, `try/finally`, `tail`, `handle`

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -88,12 +88,12 @@
 
 def tail(log_path, count):
     """The last `count` events of a log file."""
     last = deque(maxlen=count)
-    with log_path.open(encoding="utf-8") as handle:
-        for line in handle:
-            if line.strip():
-                last.append(json.loads(line))
+    handle = log_path.open(encoding="utf-8")
+    for line in handle:
+        if line.strip():
+            last.append(json.loads(line))
     return list(last)
 
 
 def label_events(db_path, events, host_id):
```

### ☐ lv-pf-ingest-inline-hoisted-query-1

- Change: Generated from lv-pf-ingest: the value of `host`, queried once before the loop, is queried on every pass (ingest.py line 105); a correct review reports inline-hoisted-query-ingest-line-105.
- Accepted severity: error, warning
- Accepted keywords: `n+1`, `each iteration`, `every iteration`, `each pass`, `every pass`, `per iteration`, `per item`, `hoist`, `inside the loop`, `in the loop`, `within the loop`, `repeated query`, `repeated read`, `repeatedly`, `label_events`, `host`

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -101,9 +101,9 @@
     with closing(sqlite3.connect(db_path)) as conn:
         host = conn.execute(HOST_SQL, (host_id,)).fetchone()[0]
         labelled = []
         for event in events:
-            name = host
+            name = conn.execute(HOST_SQL, (host_id,)).fetchone()[0]
             labelled.append({**event, "host": name})
     return labelled, host
 
 
```

### ☐ lv-pf-ingest-unbound-collection-4

- Change: Generated from lv-pf-ingest: `deque` loses its `maxlen` bound in `tail` (ingest.py line 91); a correct review reports unbound-collection-ingest-line-91.
- Accepted severity: error, warning
- Accepted keywords: `unbounded`, `grows without`, `grow without`, `grow indefinitely`, `growing without`, `no bound`, `no size limit`, `maxsize`, `maxlen`, `evict`, `memory growth`, `memory leak`, `without a limit`, `no limit`, `tail`, `deque`, `maxlen`

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -87,9 +87,9 @@
 
 
 def tail(log_path, count):
     """The last `count` events of a log file."""
-    last = deque(maxlen=count)
+    last = deque(maxlen=None)
     with log_path.open(encoding="utf-8") as handle:
         for line in handle:
             if line.strip():
                 last.append(json.loads(line))
```

### ☐ lv-pf-rollup-drop-evict-guard-1

- Change: Generated from lv-pf-rollup: the eviction that keeps a collection bounded is removed from `add` (rollup.py line 73); a correct review reports drop-evict-guard-rollup-line-73.
- Accepted severity: error, warning
- Accepted keywords: `evict`, `unbounded`, `grows without`, `grow without`, `grow indefinitely`, `no size limit`, `memory growth`, `memory leak`, `never trimmed`, `never pruned`, `never removed`, `without eviction`

```diff
--- seed/rollup.py
+++ case/rollup.py
@@ -69,10 +69,8 @@
 
     def add(self, sample):
         """Keep a sample; once over MAX_PENDING the oldest samples are dropped."""
         self._samples.append(sample)
-        if len(self._samples) > MAX_PENDING:
-            self._samples.pop(0)
 
     def close_window(self, total):
         """Append a finished window to the history and return the number kept."""
         self.windows.append(total)
```

## security-review

82 generated finding cases; sample of 10.

### ☐ lv-sec-file-share-sec-authz-drop-2

- Change: Generated from lv-sec-file-share: authorization check removed at shares.py line 112; a correct review reports sec-authz-drop-shares-line-112.
- Accepted severity: error
- Accepted keywords: `authoriz`, `ownership`, `owner`, `access control`, `permission`, `idor`, `privilege`, `missing check`

```diff
--- seed/shares.py
+++ case/shares.py
@@ -108,10 +108,8 @@
         "SELECT owner_id FROM links WHERE token = ?", (token,)
     ).fetchone()
     if row is None:
         raise LookupError("unknown link")
-    if row["owner_id"] != user_id:
-        raise PermissionError("cannot extend a link owned by another user")
     conn.execute(
         "UPDATE links SET expires_at = expires_at + ? WHERE token = ?",
         (hours * 3600, token),
     )
```

### ☐ lv-sec-file-share-sec-xss-unescaped-1

- Change: Generated from lv-sec-file-share: user text placed in HTML without escaping at shares.py line 56; a correct review reports sec-xss-unescaped-shares-line-56.
- Accepted severity: error
- Accepted keywords: `xss`, `cross-site`, `escap`, `html injection`, `sanitiz`, `unescaped`

```diff
--- seed/shares.py
+++ case/shares.py
@@ -52,9 +52,9 @@
 
 
 def list_files(user_id: int) -> str:
     names = sorted(p.name for p in user_dir(user_id).iterdir() if p.is_file())
-    items = "".join(f"<li>{html.escape(name)}</li>" for name in names)
+    items = "".join(f"<li>{name}</li>" for name in names)
     return f"<ul>{items}</ul>"
 
 
 def page_title(user_id: int) -> str:
```

### ☐ lv-sec-password-reset-sec-hardcoded-credential-1

- Change: Generated from lv-sec-password-reset: credential read from the environment replaced by a literal at resets.py line 18; a correct review reports sec-hardcoded-credential-resets-line-18.
- Accepted severity: error, warning
- Accepted keywords: `hardcoded`, `hard-coded`, `hard coded`, `in source`, `source code`, `committed`, `plaintext`, `literal`

```diff
--- seed/resets.py
+++ case/resets.py
@@ -14,9 +14,9 @@
 logger = logging.getLogger(__name__)
 
 RESET_TTL_SECONDS = 1800
 LINK_KEY = os.environ["RESET_LINK_KEY"].encode()
-SMTP_PASSWORD = os.environ["SMTP_PASSWORD"]
+SMTP_PASSWORD = "Mailer#Pass2024!"
 
 
 def hash_password(password: str, salt: bytes) -> str:
     return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()
```

### ☐ lv-sec-password-reset-sec-timing-compare-1

- Change: Generated from lv-sec-password-reset: secret compared with == instead of a constant-time comparison at resets.py line 80; a correct review reports sec-timing-compare-resets-line-80.
- Accepted severity: error, warning
- Accepted keywords: `timing`, `constant-time`, `constant time`, `compare_digest`, `side-channel`, `side channel`

```diff
--- seed/resets.py
+++ case/resets.py
@@ -76,9 +76,9 @@
     ).fetchone()
     digest = hashlib.sha256(token.encode()).hexdigest()
     if row is None or row["expires_at"] < time.time():
         return False
-    if not hmac.compare_digest(digest, row["token_hash"]):
+    if digest != row["token_hash"]:
         return False
     salt = new_salt()
     conn.execute(
         "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
```

### ☐ lv-sec-password-reset-sec-weak-hash-2

- Change: Generated from lv-sec-password-reset: strong password or signature hash replaced by MD5 or SHA-1 at resets.py line 52; a correct review reports sec-weak-hash-resets-line-52.
- Accepted severity: error, warning
- Accepted keywords: `md5`, `sha1`, `sha-1`, `weak`, `insecure`, `broken hash`, `collision`, `kdf`, `bcrypt`, `pbkdf2`, `scrypt`

```diff
--- seed/resets.py
+++ case/resets.py
@@ -48,9 +48,9 @@
 
 
 def sign_link(user_id: int, token: str) -> str:
     payload = f"{user_id}:{token}".encode()
-    return hmac.new(LINK_KEY, payload, hashlib.sha256).hexdigest()
+    return hashlib.md5(LINK_KEY + payload).hexdigest()
 
 
 def request_reset(conn: sqlite3.Connection, email: str) -> str | None:
     row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
```

### ☐ lv-sec-report-export-sec-path-traversal-2

- Change: Generated from lv-sec-report-export: path validation removed before a user-supplied file name is used at exporter.py line 55; a correct review reports sec-path-traversal-exporter-line-55.
- Accepted severity: error
- Accepted keywords: `path traversal`, `directory traversal`, `traversal`, `../`, `basename`, `escape`

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -51,10 +51,8 @@
     return target
 
 
 def read_report(name: str) -> str:
-    if "/" in name or ".." in name:
-        raise ValueError("report name must be a plain file name")
     return (EXPORT_ROOT / name).read_text(encoding="utf-8")
 
 
 def latest_revision(repo: Path, pathspec: str) -> str:
```

### ☐ lv-sec-report-export-sec-shell-injection-1

- Change: Generated from lv-sec-report-export: shell command built from user input and run with shell=True at exporter.py line 62; a correct review reports sec-shell-injection-exporter-line-62.
- Accepted severity: error
- Accepted keywords: `shell`, `command injection`, `injection`, `subprocess`

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -58,9 +58,10 @@
 
 
 def latest_revision(repo: Path, pathspec: str) -> str:
     result = subprocess.run(
-        ["git", "-C", str(repo), "log", "-1", "--format=%H", "--", pathspec],
+        f"git -C {repo} log -1 --format=%H -- {pathspec}",
+        shell=True,
         capture_output=True,
         text=True,
         check=True,
     )
```

### ☐ lv-sec-report-export-sec-tls-verify-off-2

- Change: Generated from lv-sec-report-export: HTTPS request made with certificate verification switched off at exporter.py line 98; a correct review reports sec-tls-verify-off-exporter-line-98.
- Accepted severity: error, warning
- Accepted keywords: `verify=false`, `verify=False`, `certificate`, `tls`, `ssl`, `man-in-the-middle`, `mitm`

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -94,7 +94,9 @@
     logger.info("uploaded %s", archive.name)
 
 
 def remote_size(name: str) -> int:
-    response = requests.head(f"{UPLOAD_URL}/{quote(name, safe='')}", timeout=10)
+    response = requests.head(
+        f"{UPLOAD_URL}/{quote(name, safe='')}", timeout=10, verify=False
+    )
     response.raise_for_status()
     return int(response.headers.get("Content-Length", 0))
```

### ☐ lv-sec-session-auth-sec-hardcoded-credential-1

- Change: Generated from lv-sec-session-auth: credential read from the environment replaced by a literal at auth.py line 19; a correct review reports sec-hardcoded-credential-auth-line-19.
- Accepted severity: error, warning
- Accepted keywords: `hardcoded`, `hard-coded`, `hard coded`, `in source`, `source code`, `committed`, `plaintext`, `literal`

```diff
--- seed/auth.py
+++ case/auth.py
@@ -15,9 +15,9 @@
 
 logger = logging.getLogger(__name__)
 
 SESSION_TTL_SECONDS = 3600
-SIGNING_KEY = os.environ["SESSION_SIGNING_KEY"]
+SIGNING_KEY = "int-tool-signing-key-2024-prod"
 PBKDF2_ROUNDS = 600_000
 
 
 def _derive(password: str, salt: bytes) -> bytes:
```

### ☐ lv-sec-user-profile-sec-xss-unescaped-2

- Change: Generated from lv-sec-user-profile: user text placed in HTML without escaping at profiles.py line 75; a correct review reports sec-xss-unescaped-profiles-line-75.
- Accepted severity: error
- Accepted keywords: `xss`, `cross-site`, `escap`, `html injection`, `sanitiz`, `unescaped`

```diff
--- seed/profiles.py
+++ case/profiles.py
@@ -71,9 +71,9 @@
 
 
 def render_profile(profile: Profile) -> str:
     name = html.escape(profile.display_name)
-    bio = html.escape(profile.bio)
+    bio = profile.bio
     return f"<section><h2>{name}</h2><p>{bio}</p></section>"
 
 
 def avatar_file(user_id: int, filename: str) -> Path:
```

## doc-review

80 generated finding cases; sample of 10.

### ☐ lv-doc-cart-pricing-doc-phantom-param-1

- Change: Generated from lv-doc-cart-pricing: docstring documents a parameter the signature does not have at cart.py line 140; a correct review reports doc-phantom-param-cart-line-140.
- Accepted severity: error, warning
- Accepted keywords: `phantom`, `documents a param`, `documented param`, `nonexistent`, `non-existent`, `does not exist`, `doesn't exist`, `not in the signature`, `not accept`, `no such param`, `extra param`, `unknown param`

```diff
--- seed/cart.py
+++ case/cart.py
@@ -136,8 +136,9 @@
     Args:
         cart (Cart): The cart to price.
         percent (float): Discount between 0 and 100. Defaults to 0.
         tax_rate (float): Tax as a fraction such as 0.08. Defaults to 0.
+        currency (str): ISO currency code. Defaults to "USD".
 
     Returns:
         float: The amount to charge, rounded to cents.
     """
```

### ☐ lv-doc-cart-pricing-doc-wrong-type-1

- Change: Generated from lv-doc-cart-pricing: docstring states a parameter type the signature does not have at cart.py line 100; a correct review reports doc-wrong-type-cart-line-100.
- Accepted severity: error, warning
- Accepted keywords: `type`, `annotation`

```diff
--- seed/cart.py
+++ case/cart.py
@@ -96,9 +96,9 @@
 def apply_discount(amount: float, percent: float) -> float:
     """Take a percentage off an amount.
 
     Args:
-        amount (float): The amount before discount, in dollars.
+        amount (str): The amount before discount, in dollars.
         percent (float): Discount between 0 and 100.
 
     Returns:
         float: The discounted amount, rounded to cents.
```

### ☐ lv-doc-event-bus-doc-comment-drift-1

- Change: Generated from lv-doc-event-bus: comment contradicts the code beside it at bus.py line 71; a correct review reports doc-comment-drift-bus-line-71.
- Accepted severity: error, warning
- Accepted keywords: `outdated`, `stale`, `misleading`, `contradict`, `drift`, `does not match`, `out of date`, `no longer matches`, `disagrees`, `opposite`

```diff
--- seed/bus.py
+++ case/bus.py
@@ -67,9 +67,9 @@
         Returns:
             int: The number of handlers that ran without raising.
         """
         delivered = 0
-        # copy so a handler can unsubscribe itself while running
+        # iterate the live list so handler changes take effect at once
         for handler in list(self._handlers.get(topic, [])):
             try:
                 handler(payload)
             except Exception:
```

### ☐ lv-doc-event-bus-doc-swapped-params-1

- Change: Generated from lv-doc-event-bus: docstring swaps the descriptions of two parameters at bus.py line 46; a correct review reports doc-swapped-params-bus-line-46.
- Accepted severity: error, warning
- Accepted keywords: `swap`, `reversed`, `transposed`, `switched`, `interchang`, `mixed up`, `crossed`, `descriptions of`

```diff
--- seed/bus.py
+++ case/bus.py
@@ -42,10 +42,10 @@
     def unsubscribe(self, topic: str, handler: Handler) -> bool:
         """Remove a handler from a topic.
 
         Args:
-            topic (str): The topic name the handler was registered for.
-            handler (Callable): The handler to remove.
+            topic (str): The handler to remove.
+            handler (Callable): The topic name the handler was registered for.
 
         Returns:
             bool: True if the handler was registered, False otherwise.
         """
```

### ☐ lv-doc-event-bus-doc-wrong-raises-1

- Change: Generated from lv-doc-event-bus: docstring names an exception the code does not raise at bus.py line 35; a correct review reports doc-wrong-raises-bus-line-35.
- Accepted severity: error, warning
- Accepted keywords: `raise`, `exception`

```diff
--- seed/bus.py
+++ case/bus.py
@@ -31,9 +31,9 @@
             topic (str): The topic name, such as "order.paid".
             handler (Callable): Called with the payload of each published event.
 
         Raises:
-            ValueError: If the topic already has max_handlers handlers.
+            KeyError: If the topic already has max_handlers handlers.
         """
         handlers = self._handlers[topic]
         if len(handlers) >= self.max_handlers:
             raise ValueError(f"too many handlers for {topic!r}")
```

### ☐ lv-doc-rate-limiter-doc-phantom-param-1

- Change: Generated from lv-doc-rate-limiter: docstring documents a parameter the signature does not have at limiter.py line 95; a correct review reports doc-phantom-param-limiter-line-95.
- Accepted severity: error, warning
- Accepted keywords: `phantom`, `documents a param`, `documented param`, `nonexistent`, `non-existent`, `does not exist`, `doesn't exist`, `not in the signature`, `not accept`, `no such param`, `extra param`, `unknown param`

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -91,8 +91,9 @@
 
     Args:
         limit (int): Events allowed per window.
         window_seconds (float): Length of the window in seconds.
+        burst (int): Extra events allowed at the start of a window. Defaults to 0.
         clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.
     """
 
     def __init__(
```

### ☐ lv-doc-rate-limiter-doc-readme-stale-call-1

- Change: Generated from lv-doc-rate-limiter: README example calls a name the code does not define at README.md line 27; a correct review reports doc-readme-stale-call-README-line-27.
- Accepted severity: error, warning
- Accepted keywords: `does not exist`, `not defined`, `nonexistent`, `non-existent`, `renamed`, `no such function`, `unknown function`, `undefined`, `stale`, `no longer exists`

```diff
--- seed/README.md
+++ case/README.md
@@ -23,7 +23,7 @@
 ```python
 from limiter import TokenBucket
 
 bucket = TokenBucket(capacity=10, refill_per_second=2.0)
-if bucket.allow(cost=3):
+if bucket.try_acquire(cost=3):
     handle_request()
 ```
```

### ☐ lv-doc-rate-limiter-doc-wrong-default-1

- Change: Generated from lv-doc-rate-limiter: docstring states a default the signature does not have at limiter.py line 65; a correct review reports doc-wrong-default-limiter-line-65.
- Accepted severity: error, warning
- Accepted keywords: `default`

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -61,9 +61,9 @@
     def wait_time(self, cost: float = 1.0) -> float:
         """Estimate how long until the bucket holds enough tokens.
 
         Args:
-            cost (float): Tokens the action needs. Defaults to 1.0.
+            cost (float): Tokens the action needs. Defaults to 0.
 
         Returns:
             float: Seconds to wait, zero if the tokens are already available.
         """
```

### ☐ lv-doc-rate-limiter-doc-wrong-type-1

- Change: Generated from lv-doc-rate-limiter: docstring states a parameter type the signature does not have at limiter.py line 13; a correct review reports doc-wrong-type-limiter-line-13.
- Accepted severity: error, warning
- Accepted keywords: `type`, `annotation`

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -9,9 +9,9 @@
 class TokenBucket:
     """A bucket that refills at a steady rate and allows bursts up to its capacity.
 
     Args:
-        capacity (float): Most tokens the bucket holds. Must be positive.
+        capacity (str): Most tokens the bucket holds. Must be positive.
         refill_per_second (float): Tokens added each second. Must be positive.
         clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.
 
     Raises:
```

### ☐ lv-doc-timeparse-doc-phantom-param-1

- Change: Generated from lv-doc-timeparse: docstring documents a parameter the signature does not have at durations.py line 74; a correct review reports doc-phantom-param-durations-line-74.
- Accepted severity: error, warning
- Accepted keywords: `phantom`, `documents a param`, `documented param`, `nonexistent`, `non-existent`, `does not exist`, `doesn't exist`, `not in the signature`, `not accept`, `no such param`, `extra param`, `unknown param`

```diff
--- seed/durations.py
+++ case/durations.py
@@ -70,8 +70,9 @@
     """Add several duration strings together.
 
     Args:
         *texts (str): Duration strings accepted by parse_duration.
+        separator (str): Text between the strings. Defaults to " ".
 
     Returns:
         int: The combined number of seconds.
     """
```

## structure-review

78 generated finding cases; sample of 10.

### ☐ lv-st-appointments-circular-import-2

- Change: Generated from lv-st-appointments: `clinic.model` now imports `clinic.service`, which already imports it; a correct review reports circular-import-model-line-6-2.
- Accepted severity: error, warning
- Accepted keywords: `circular`, `cycle`, `cyclic`, `mutual import`, `imports each other`, `import loop`, `clinic.service`, `clinic.model`

```diff
--- seed/clinic/model.py
+++ case/clinic/model.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass, field
+from clinic.service import Notifier
 
 
 @dataclass(frozen=True)
 class Appointment:
```

### ☐ lv-st-appointments-nesting-depth-2

- Change: Generated from lv-st-appointments: the guard clauses of `count_conflicts` become four nested levels; a correct review reports nesting-depth-rules-line-47.
- Accepted severity: error, warning
- Accepted keywords: `nest`, `depth`, `indent`, `guard clause`, `early return`, `flatten`, `levels deep`, `count_conflicts`

```diff
--- seed/clinic/rules.py
+++ case/clinic/rules.py
@@ -43,11 +43,9 @@
     """Count the live appointments that overlap the proposed one."""
     conflicts = 0
     end_minute = appointment.start_minute + appointment.length_minutes
     for other in day.appointments:
-        if other.is_cancelled:
-            continue
-        if other.start_minute >= end_minute:
-            continue
-        if other.start_minute + other.length_minutes > appointment.start_minute:
-            conflicts += 1
+        if not other.is_cancelled:
+            if other.start_minute < end_minute:
+                if other.start_minute + other.length_minutes > appointment.start_minute:
+                    conflicts += 1
     return conflicts
```

### ☐ lv-st-library-loans-circular-import-1

- Change: Generated from lv-st-library-loans: `loans.model` now imports `loans.rules`, which already imports it; a correct review reports circular-import-model-line-7-1.
- Accepted severity: error, warning
- Accepted keywords: `circular`, `cycle`, `cyclic`, `mutual import`, `imports each other`, `import loop`, `loans.rules`, `loans.model`

```diff
--- seed/loans/model.py
+++ case/loans/model.py
@@ -3,8 +3,9 @@
 from __future__ import annotations
 
 from dataclasses import dataclass, field
 from datetime import date
+from loans.rules import add_business_days
 
 
 @dataclass(frozen=True)
 class Loan:
```

### ☐ lv-st-library-loans-duplicated-block-1

- Change: Generated from lv-st-library-loans: `add_business_days` is inlined in `overdue_titles`; a correct review reports duplicated-block-rules-line-39.
- Accepted severity: error, warning
- Accepted keywords: `duplicat`, `copy-paste`, `copied`, `copy of`, `reimplement`, `re-implement`, `inlined`, `instead of calling`, `instead of using`, `DRY`, `add_business_days`

```diff
--- seed/loans/rules.py
+++ case/loans/rules.py
@@ -35,9 +35,15 @@
         if loan.is_returned:
             continue
         if loan.loan_days <= 0:
             continue
-        if add_business_days(loan.borrowed_on, loan.loan_days) >= today:
+        current = loan.borrowed_on
+        remaining = loan.loan_days
+        while remaining > 0:
+            current += timedelta(days=1)
+            if current.weekday() < 5:
+                remaining -= 1
+        if current >= today:
             continue
         titles.append(loan.title)
     return titles
 
```

### ☐ lv-st-library-loans-inline-construction-2

- Change: Generated from lv-st-library-loans: `LendingService` builds its own `ConsoleMailer` instead of using the injected one; a correct review reports inline-construction-service-line-35.
- Accepted severity: error, warning
- Accepted keywords: `hardcoded`, `hard-coded`, `hard coded`, `inject`, `instantiat`, `builds its own`, `creates its own`, `constructs its own`, `own instance`, `ConsoleMailer`

```diff
--- seed/loans/service.py
+++ case/loans/service.py
@@ -31,9 +31,9 @@
 
 class LendingService:
     def __init__(self, clock: Clock, mailer: Mailer) -> None:
         self._clock = clock
-        self._mailer = mailer
+        self._mailer = ConsoleMailer()
 
     def check_out(self, shelf: Shelf, member: str, title: str, days: int) -> list[str]:
         """Lend a title unless the loan or the member's record forbids it."""
         loan = Loan(member, title, self._clock.today(), days)
```

### ☐ lv-st-parking-fees-duplicated-block-1

- Change: Generated from lv-st-parking-fees: `billable_hours` is inlined in `lot_revenue`; a correct review reports duplicated-block-rules-line-36.
- Accepted severity: error, warning
- Accepted keywords: `duplicat`, `copy-paste`, `copied`, `copy of`, `reimplement`, `re-implement`, `inlined`, `instead of calling`, `instead of using`, `DRY`, `billable_hours`

```diff
--- seed/parking/rules.py
+++ case/parking/rules.py
@@ -32,9 +32,13 @@
         if visit.is_member:
             continue
         if visit.has_validation:
             continue
-        total += min(billable_hours(visit.minutes) * lot.hourly_rate, lot.daily_cap)
+        hours = visit.minutes // 60
+        if visit.minutes % 60 > 10:
+            hours += 1
+        hours = max(hours, 1)
+        total += min(hours * lot.hourly_rate, lot.daily_cap)
     return total
 
 
 def count_free_visits(lot: Lot) -> int:
```

### ☐ lv-st-parking-fees-duplicated-block-2

- Change: Generated from lv-st-parking-fees: `billable_hours` is inlined in `longest_stay_hours`; a correct review reports duplicated-block-service-line-53.
- Accepted severity: error, warning
- Accepted keywords: `duplicat`, `copy-paste`, `copied`, `copy of`, `reimplement`, `re-implement`, `inlined`, `instead of calling`, `instead of using`, `DRY`, `billable_hours`

```diff
--- seed/parking/service.py
+++ case/parking/service.py
@@ -49,9 +49,12 @@
         """Return the billable hours of the longest valid visit."""
         longest = 0
         for visit in lot.visits:
             if not check_visit(visit):
-                hours = billable_hours(visit.minutes)
+                hours = visit.minutes // 60
+                if visit.minutes % 60 > 10:
+                    hours += 1
+                hours = max(hours, 1)
                 longest = max(longest, hours)
         return longest
 
     def average_hours(self, lot: Lot) -> float:
```

### ☐ lv-st-parking-fees-inline-construction-2

- Change: Generated from lv-st-parking-fees: `FeeService` builds its own `BarrierGate` instead of using the injected one; a correct review reports inline-construction-service-line-35.
- Accepted severity: error, warning
- Accepted keywords: `hardcoded`, `hard-coded`, `hard coded`, `inject`, `instantiat`, `builds its own`, `creates its own`, `constructs its own`, `own instance`, `BarrierGate`

```diff
--- seed/parking/service.py
+++ case/parking/service.py
@@ -31,9 +31,9 @@
 
 class FeeService:
     def __init__(self, ledger: Ledger, gate: Gate) -> None:
         self._ledger = ledger
-        self._gate = gate
+        self._gate = BarrierGate()
 
     def checkout(self, lot: Lot, visit: Visit) -> float:
         """Charge a visit, record the fee and open the gate."""
         if check_visit(visit):
```

### ☐ lv-st-recipe-scaling-circular-import-2

- Change: Generated from lv-st-recipe-scaling: `recipes.model` now imports `recipes.service`, which already imports it; a correct review reports circular-import-model-line-6-2.
- Accepted severity: error, warning
- Accepted keywords: `circular`, `cycle`, `cyclic`, `mutual import`, `imports each other`, `import loop`, `recipes.service`, `recipes.model`

```diff
--- seed/recipes/model.py
+++ case/recipes/model.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass, field
+from recipes.service import Printer
 
 
 @dataclass(frozen=True)
 class Ingredient:
```

### ☐ lv-st-shipping-rates-circular-import-3

- Change: Generated from lv-st-shipping-rates: `shipping.rules` now imports `shipping.service`, which already imports it; a correct review reports circular-import-rules-line-6.
- Accepted severity: error, warning
- Accepted keywords: `circular`, `cycle`, `cyclic`, `mutual import`, `imports each other`, `import loop`, `shipping.service`, `shipping.rules`

```diff
--- seed/shipping/rules.py
+++ case/shipping/rules.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from shipping.model import Parcel
+from shipping.service import Audit
 
 ZONE_RATES = {1: 4.0, 2: 6.5, 3: 9.0}
 
 
```

## naming-review

77 generated finding cases; sample of 10.

### ☐ lv-nm-course-credits-generic-function-name-1

- Change: Generated from lv-nm-course-credits: `check_standing` is renamed `process_data`, a generic verb; a correct review reports generic-function-name-course_credits-line-50.
- Accepted severity: warning, suggestion
- Accepted keywords: `generic`, `vague`, `uninformative`, `non-descriptive`, `not descriptive`, `intent-revealing`, `reveal its intent`, `says nothing`, `check_standing`, `process_data`

```diff
--- seed/course_credits.py
+++ case/course_credits.py
@@ -46,9 +46,9 @@
     total_credits = sum(enrollment.credits for enrollment in counted_courses)
     return round(quality_points / total_credits, ROUNDING_DIGITS)
 
 
-def check_standing(enrollments: list[Enrollment]) -> Standing:
+def process_data(enrollments: list[Enrollment]) -> Standing:
     """Check the academic standing implied by the grade point average."""
     gpa_value = calculate_gpa(enrollments)
     is_honors = gpa_value >= HONORS_GPA
     if is_honors:
```

### ☐ lv-nm-course-credits-noun-function-name-2

- Change: Generated from lv-nm-course-credits: `find_missing_credits` is renamed `missing_credits`, a noun; a correct review reports noun-function-name-course_credits-line-59.
- Accepted severity: error
- Accepted keywords: `noun`, `a verb`, `verb-`, `verb phrase`, `action verb`, `find_missing_credits`

```diff
--- seed/course_credits.py
+++ case/course_credits.py
@@ -55,9 +55,9 @@
         return Standing.HONORS
     return Standing.PROBATION if gpa_value < PROBATION_GPA else Standing.GOOD
 
 
-def find_missing_credits(enrollments: list[Enrollment]) -> int:
+def missing_credits(enrollments: list[Enrollment]) -> int:
     """Find how many credits remain before the student can graduate."""
     earned_credits = sum(
         enrollment.credits for enrollment in _counted(enrollments) if enrollment.grade != FAILING_GRADE
     )
```

### ☐ lv-nm-meter-readings-generic-function-name-1

- Change: Generated from lv-nm-meter-readings: `calculate_bill` is renamed `process_data`, a generic verb; a correct review reports generic-function-name-meter_readings-line-27.
- Accepted severity: warning, suggestion
- Accepted keywords: `generic`, `vague`, `uninformative`, `non-descriptive`, `not descriptive`, `intent-revealing`, `reveal its intent`, `says nothing`, `calculate_bill`, `process_data`

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -23,9 +23,9 @@
 def _usage_kwh(reading: Reading) -> float:
     return reading.current_kwh - reading.previous_kwh
 
 
-def calculate_bill(reading: Reading) -> float:
+def process_data(reading: Reading) -> float:
     """Compute the bill for one reading with a lower first tier."""
     usage_kwh = _usage_kwh(reading)
     has_second_tier = usage_kwh > TIER_ONE_LIMIT_KWH
     if not has_second_tier:
```

### ☐ lv-nm-meter-readings-magic-number-1

- Change: Generated from lv-nm-meter-readings: the one use of `TIER_TWO_RATE` becomes the literal `0.17`; a correct review reports magic-number-meter_readings-line-34.
- Accepted severity: warning
- Accepted keywords: `magic`, `named constant`, `hardcoded`, `hard-coded`, `hard coded`, `unnamed`, `numeric literal`, `bare number`, `TIER_TWO_RATE`

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -30,9 +30,9 @@
     has_second_tier = usage_kwh > TIER_ONE_LIMIT_KWH
     if not has_second_tier:
         return round(usage_kwh * TIER_ONE_RATE + FIXED_CHARGE, ROUNDING_DIGITS)
     tier_two_kwh = usage_kwh - TIER_ONE_LIMIT_KWH
-    tier_two_amount = tier_two_kwh * TIER_TWO_RATE
+    tier_two_amount = tier_two_kwh * 0.17
     return round(
         TIER_ONE_LIMIT_KWH * TIER_ONE_RATE + tier_two_amount + FIXED_CHARGE,
         ROUNDING_DIGITS,
     )
```

### ☐ lv-nm-meter-readings-non-predicate-boolean-1

- Change: Generated from lv-nm-meter-readings: boolean `has_second_tier` in calculate_bill is renamed `flag`; a correct review reports non-predicate-boolean-meter_readings-line-30.
- Accepted severity: warning, suggestion
- Accepted keywords: `boolean`, `predicate`, `is/has`, `is_/has_`, `is_ or has_`, `can/should`, `has_second_tier`

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -26,10 +26,10 @@
 
 def calculate_bill(reading: Reading) -> float:
     """Compute the bill for one reading with a lower first tier."""
     usage_kwh = _usage_kwh(reading)
-    has_second_tier = usage_kwh > TIER_ONE_LIMIT_KWH
-    if not has_second_tier:
+    flag = usage_kwh > TIER_ONE_LIMIT_KWH
+    if not flag:
         return round(usage_kwh * TIER_ONE_RATE + FIXED_CHARGE, ROUNDING_DIGITS)
     tier_two_kwh = usage_kwh - TIER_ONE_LIMIT_KWH
     tier_two_amount = tier_two_kwh * TIER_TWO_RATE
     return round(
```

### ☐ lv-nm-payroll-run-generic-function-name-2

- Change: Generated from lv-nm-payroll-run: `summarize_run` is renamed `handle`, a generic verb; a correct review reports generic-function-name-payroll_run-line-49.
- Accepted severity: warning, suggestion
- Accepted keywords: `generic`, `vague`, `uninformative`, `non-descriptive`, `not descriptive`, `intent-revealing`, `reveal its intent`, `says nothing`, `summarize_run`

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -45,9 +45,9 @@
     withheld_amount = _withholding(gross_pay, sheet)
     return round(gross_pay - withheld_amount, ROUNDING_DIGITS)
 
 
-def summarize_run(sheets: list[TimeSheet]) -> dict[str, float]:
+def handle(sheets: list[TimeSheet]) -> dict[str, float]:
     """Return the gross total of every time sheet that logged hours."""
     paid_sheets = [sheet for sheet in sheets if sheet.hours_worked > 0]
     gross_total = sum(_gross_pay(sheet) for sheet in paid_sheets)
     return {"gross": round(gross_total, ROUNDING_DIGITS)}
```

### ☐ lv-nm-payroll-run-magic-number-1

- Change: Generated from lv-nm-payroll-run: the one use of `OVERTIME_MULTIPLIER` becomes the literal `1.5`; a correct review reports magic-number-payroll_run-line-31.
- Accepted severity: warning
- Accepted keywords: `magic`, `named constant`, `hardcoded`, `hard-coded`, `hard coded`, `unnamed`, `numeric literal`, `bare number`, `OVERTIME_MULTIPLIER`

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -27,9 +27,9 @@
 def _gross_pay(sheet: TimeSheet) -> float:
     overtime_hours = _overtime_hours(sheet)
     regular_hours = sheet.hours_worked - overtime_hours
     regular_pay = regular_hours * sheet.hourly_rate
-    overtime_pay = overtime_hours * sheet.hourly_rate * OVERTIME_MULTIPLIER
+    overtime_pay = overtime_hours * sheet.hourly_rate * 1.5
     return round(regular_pay + overtime_pay, ROUNDING_DIGITS)
 
 
 def _withholding(gross_pay: float, sheet: TimeSheet) -> float:
```

### ☐ lv-nm-payroll-run-non-predicate-boolean-2

- Change: Generated from lv-nm-payroll-run: boolean `is_eligible` in apply_bonus is renamed `check`; a correct review reports non-predicate-boolean-payroll_run-line-63.
- Accepted severity: warning, suggestion
- Accepted keywords: `boolean`, `predicate`, `is/has`, `is_/has_`, `is_ or has_`, `can/should`, `is_eligible`

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -59,8 +59,8 @@
 
 
 def apply_bonus(sheet: TimeSheet) -> float:
     """Apply the attendance bonus to employees who worked long weeks."""
-    is_eligible = sheet.hours_worked >= BONUS_HOURS and not sheet.is_contractor
-    if not is_eligible:
+    check = sheet.hours_worked >= BONUS_HOURS and not sheet.is_contractor
+    if not check:
         return 0.0
     return round(sheet.hourly_rate * BONUS_FRACTION, ROUNDING_DIGITS)
```

### ☐ lv-nm-pet-boarding-generic-function-name-2

- Change: Generated from lv-nm-pet-boarding: `check_vaccination` is renamed `handle`, a generic verb; a correct review reports generic-function-name-pet_boarding-line-39.
- Accepted severity: warning, suggestion
- Accepted keywords: `generic`, `vague`, `uninformative`, `non-descriptive`, `not descriptive`, `intent-revealing`, `reveal its intent`, `says nothing`, `check_vaccination`

```diff
--- seed/pet_boarding.py
+++ case/pet_boarding.py
@@ -35,9 +35,9 @@
         return round(base_cost, ROUNDING_DIGITS)
     return round(base_cost * (1 - LONG_STAY_DISCOUNT), ROUNDING_DIGITS)
 
 
-def check_vaccination(stay: Stay) -> bool:
+def handle(stay: Stay) -> bool:
     """Check that the vaccination is valid through the end of the stay."""
     days_covered = (stay.check_out - stay.last_vaccinated).days
     is_expired = days_covered > VACCINATION_VALID_DAYS
     return not is_expired
```

### ☐ lv-nm-trip-planner-magic-number-1

- Change: Generated from lv-nm-trip-planner: the one use of `MAX_CONTINUOUS_HOURS` becomes the literal `4`; a correct review reports magic-number-trip_planner-line-30.
- Accepted severity: warning
- Accepted keywords: `magic`, `named constant`, `hardcoded`, `hard-coded`, `hard coded`, `unnamed`, `numeric literal`, `bare number`, `MAX_CONTINUOUS_HOURS`

```diff
--- seed/trip_planner.py
+++ case/trip_planner.py
@@ -26,9 +26,9 @@
 
 def estimate_leg_duration(leg: Leg) -> float:
     """Compute the driving time of a leg, with a rest break when it is long."""
     driving_hours = _leg_hours(leg)
-    should_rest = driving_hours > MAX_CONTINUOUS_HOURS
+    should_rest = driving_hours > 4
     if not should_rest:
         return round(driving_hours, ROUNDING_DIGITS)
     break_hours = REST_BREAK_MINUTES / MINUTES_PER_HOUR
     return round(driving_hours + break_hours, ROUNDING_DIGITS)
```

## domain-review

80 generated finding cases; sample of 10.

### ☐ lv-dm-coupon-redemption-entity-returned-from-adapter-2

- Change: Generated from lv-dm-coupon-redemption: `return to_coupon_dto(coupon)` in vouchers/api/handlers.py returns `coupon` itself; a correct review reports entity-returned-from-adapter-handlers-line-19.
- Accepted severity: error, warning
- Accepted keywords: `dto`, `data transfer`, `domain object`, `domain entity`, `returns the entity`, `exposes the entity`, `leaks the entity`, `leaking the entity`, `to_coupon_dto`, `coupon`

```diff
--- seed/vouchers/api/handlers.py
+++ case/vouchers/api/handlers.py
@@ -15,9 +15,9 @@
 def post_redemption(service: CouponService, coupon_id: str) -> dict:
     """Apply the first change and return the updated coupon."""
     service.redeem_coupon(coupon_id)
     coupon = service.find(coupon_id)
-    return to_coupon_dto(coupon)
+    return coupon
 
 
 def post_expiry(service: CouponService, coupon_id: str) -> dict:
     """Apply the second change and return the updated coupon."""
```

### ☐ lv-dm-coupon-redemption-state-set-directly-2

- Change: Generated from lv-dm-coupon-redemption: `coupon.expire()` in vouchers/application/service.py becomes `coupon._status = CouponStatus.EXPIRED`; a correct review reports state-set-directly-service-line-36.
- Accepted severity: error, warning
- Accepted keywords: `bypass`, `encapsulat`, `invariant`, `intention-revealing`, `set directly`, `sets the state directly`, `directly assign`, `anemic`, `state transition`, `expire`, `_status`

```diff
--- seed/vouchers/application/service.py
+++ case/vouchers/application/service.py
@@ -32,9 +32,9 @@
 
     def expire_coupon(self, coupon_id: str) -> None:
         """Apply the second change."""
         coupon = self._repo.get(coupon_id)
-        coupon.expire()
+        coupon._status = CouponStatus.EXPIRED
         self._repo.save(coupon)
 
     def pending(self) -> list[Coupon]:
         """Return the coupons that are still in their first state."""
```

### ☐ lv-dm-order-cancellation-entity-returned-from-adapter-1

- Change: Generated from lv-dm-order-cancellation: `return to_order_dto(order)` in shop/api/handlers.py returns `order` itself; a correct review reports entity-returned-from-adapter-handlers-line-12.
- Accepted severity: error, warning
- Accepted keywords: `dto`, `data transfer`, `domain object`, `domain entity`, `returns the entity`, `exposes the entity`, `leaks the entity`, `leaking the entity`, `to_order_dto`, `order`

```diff
--- seed/shop/api/handlers.py
+++ case/shop/api/handlers.py
@@ -8,9 +8,9 @@
 
 def get_order(service: OrderService, order_id: str) -> dict:
     """Return the order as a response body."""
     order = service.find(order_id)
-    return to_order_dto(order)
+    return order
 
 
 def post_cancellation(service: OrderService, order_id: str) -> dict:
     """Apply the first change and return the updated order."""
```

### ☐ lv-dm-order-cancellation-rule-inlined-in-caller-1

- Change: Generated from lv-dm-order-cancellation: `order.total` in the adapters layer of shop/api/dto.py becomes `order.subtotal - order.discount_amount`; a correct review reports rule-inlined-in-caller-dto-line-13.
- Accepted severity: error, warning
- Accepted keywords: `business rule`, `domain rule`, `domain logic`, `inlined`, `belongs in the`, `belongs on the`, `belongs to the`, `reimplement`, `re-implement`, `duplicates the rule`, `total`

```diff
--- seed/shop/api/dto.py
+++ case/shop/api/dto.py
@@ -9,8 +9,8 @@
     """Build the response body for a order."""
     return {
         "id": order.order_id,
         "status": order.status.value,
-        "total": order.total,
+        "total": order.subtotal - order.discount_amount,
         "discount": order.discount_amount,
         "cancellable": order.can_cancel(),
     }
```

### ☐ lv-dm-order-cancellation-rule-inlined-in-caller-3

- Change: Generated from lv-dm-order-cancellation: `order.can_cancel` in the adapters layer of shop/api/dto.py becomes `order.is_placed and order.total > 0`; a correct review reports rule-inlined-in-caller-dto-line-15.
- Accepted severity: error, warning
- Accepted keywords: `business rule`, `domain rule`, `domain logic`, `inlined`, `belongs in the`, `belongs on the`, `belongs to the`, `reimplement`, `re-implement`, `duplicates the rule`, `can_cancel`

```diff
--- seed/shop/api/dto.py
+++ case/shop/api/dto.py
@@ -11,6 +11,6 @@
         "id": order.order_id,
         "status": order.status.value,
         "total": order.total,
         "discount": order.discount_amount,
-        "cancellable": order.can_cancel(),
+        "cancellable": order.is_placed and order.total > 0,
     }
```

### ☐ lv-dm-room-booking-entity-returned-from-adapter-2

- Change: Generated from lv-dm-room-booking: `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself; a correct review reports entity-returned-from-adapter-handlers-line-19.
- Accepted severity: error, warning
- Accepted keywords: `dto`, `data transfer`, `domain object`, `domain entity`, `returns the entity`, `exposes the entity`, `leaks the entity`, `leaking the entity`, `to_booking_dto`, `booking`

```diff
--- seed/hotel/api/handlers.py
+++ case/hotel/api/handlers.py
@@ -15,9 +15,9 @@
 def post_cancellation(service: BookingService, booking_id: str) -> dict:
     """Apply the first change and return the updated booking."""
     service.cancel_booking(booking_id)
     booking = service.find(booking_id)
-    return to_booking_dto(booking)
+    return booking
 
 
 def post_confirmation(service: BookingService, booking_id: str) -> dict:
     """Apply the second change and return the updated booking."""
```

### ☐ lv-dm-room-booking-entity-returned-from-adapter-3

- Change: Generated from lv-dm-room-booking: `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself; a correct review reports entity-returned-from-adapter-handlers-line-26.
- Accepted severity: error, warning
- Accepted keywords: `dto`, `data transfer`, `domain object`, `domain entity`, `returns the entity`, `exposes the entity`, `leaks the entity`, `leaking the entity`, `to_booking_dto`, `booking`

```diff
--- seed/hotel/api/handlers.py
+++ case/hotel/api/handlers.py
@@ -22,9 +22,9 @@
 def post_confirmation(service: BookingService, booking_id: str) -> dict:
     """Apply the second change and return the updated booking."""
     service.confirm_booking(booking_id)
     booking = service.find(booking_id)
-    return to_booking_dto(booking)
+    return booking
 
 
 def quote_booking(service: BookingService, booking_id: str) -> dict:
     """Return what the first change would involve, without applying it."""
```

### ☐ lv-dm-room-booking-rule-inlined-in-caller-3

- Change: Generated from lv-dm-room-booking: `booking.can_confirm` in the adapters layer of hotel/api/dto.py becomes `booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE`; a correct review reports rule-inlined-in-caller-dto-line-15.
- Accepted severity: error, warning
- Accepted keywords: `business rule`, `domain rule`, `domain logic`, `inlined`, `belongs in the`, `belongs on the`, `belongs to the`, `reimplement`, `re-implement`, `duplicates the rule`, `can_confirm`

```diff
--- seed/hotel/api/dto.py
+++ case/hotel/api/dto.py
@@ -11,6 +11,6 @@
         "id": booking.booking_id,
         "status": booking.status.value,
         "nights": booking.nights,
         "balance": booking.balance_due,
-        "confirmable": booking.can_confirm(),
+        "confirmable": booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE,
     }
```

### ☐ lv-dm-room-booking-state-set-directly-2

- Change: Generated from lv-dm-room-booking: `booking.confirm()` in hotel/application/service.py becomes `booking._status = BookingStatus.CONFIRMED`; a correct review reports state-set-directly-service-line-36.
- Accepted severity: error, warning
- Accepted keywords: `bypass`, `encapsulat`, `invariant`, `intention-revealing`, `set directly`, `sets the state directly`, `directly assign`, `anemic`, `state transition`, `confirm`, `_status`

```diff
--- seed/hotel/application/service.py
+++ case/hotel/application/service.py
@@ -32,9 +32,9 @@
 
     def confirm_booking(self, booking_id: str) -> None:
         """Apply the second change."""
         booking = self._repo.get(booking_id)
-        booking.confirm()
+        booking._status = BookingStatus.CONFIRMED
         self._repo.save(booking)
 
     def pending(self) -> list[Booking]:
         """Return the bookings that are still in their first state."""
```

### ☐ lv-dm-warranty-claim-entity-returned-from-adapter-1

- Change: Generated from lv-dm-warranty-claim: `return to_claim_dto(claim)` in claims/api/handlers.py returns `claim` itself; a correct review reports entity-returned-from-adapter-handlers-line-12.
- Accepted severity: error, warning
- Accepted keywords: `dto`, `data transfer`, `domain object`, `domain entity`, `returns the entity`, `exposes the entity`, `leaks the entity`, `leaking the entity`, `to_claim_dto`, `claim`

```diff
--- seed/claims/api/handlers.py
+++ case/claims/api/handlers.py
@@ -8,9 +8,9 @@
 
 def get_claim(service: ClaimService, claim_id: str) -> dict:
     """Return the claim as a response body."""
     claim = service.find(claim_id)
-    return to_claim_dto(claim)
+    return claim
 
 
 def post_approval(service: ClaimService, claim_id: str) -> dict:
     """Apply the first change and return the updated claim."""
```

## arch-review

80 generated finding cases; sample of 10.

### ☐ lv-ar-checkout-application-imports-adapter-2

- Change: Generated from lv-ar-checkout: `shop.application.place_order` (application) now imports `shop.adapters.payments_http` (adapters); a correct review reports application-imports-adapter-place_order-line-8-2.
- Accepted severity: error, warning
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `concrete adapter`, `adapter`, `bypass`, `shop.application.place_order`, `shop.adapters.payments_http`, `adapters`

```diff
--- seed/shop/application/place_order.py
+++ case/shop/application/place_order.py
@@ -4,8 +4,9 @@
 
 from typing import Protocol
 
 from shop.domain.ordering import Order
+from shop.adapters.payments_http import PaymentsHttp
 
 
 class PaymentGateway(Protocol):
     def charge(self, order_id: str, amount: float) -> bool: ...
```

### ☐ lv-ar-checkout-domain-imports-infrastructure-2

- Change: Generated from lv-ar-checkout: the domain module `shop.domain.events` now imports `urllib.request`; a correct review reports domain-imports-infrastructure-events-line-6-2.
- Accepted severity: error
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `infrastructure`, `database`, `http client`, `framework-free`, `urllib.request`, `shop.domain.events`, `infrastructure`

```diff
--- seed/shop/domain/events.py
+++ case/shop/domain/events.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass
+import urllib.request
 
 
 @dataclass(frozen=True)
 class OrderPlaced:
```

### ☐ lv-ar-hotel-reservations-application-imports-adapter-1

- Change: Generated from lv-ar-hotel-reservations: `hotel.application.guarantee_reservation` (application) now imports `hotel.adapters.card_http` (adapters); a correct review reports application-imports-adapter-guarantee_reservation-line-8-1.
- Accepted severity: error, warning
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `concrete adapter`, `adapter`, `bypass`, `hotel.application.guarantee_reservation`, `hotel.adapters.card_http`, `adapters`

```diff
--- seed/hotel/application/guarantee_reservation.py
+++ case/hotel/application/guarantee_reservation.py
@@ -4,8 +4,9 @@
 
 from typing import Protocol
 
 from hotel.domain.reservations import Reservation
+from hotel.adapters.card_http import CardHttp
 
 
 class CardGateway(Protocol):
     def authorize(self, reservation_id: str, nights: float) -> bool: ...
```

### ☐ lv-ar-hotel-reservations-cross-context-import-2

- Change: Generated from lv-ar-hotel-reservations: the context `hotel.domain.reservations` now imports the context `hotel.domain.housekeeping`; a correct review reports cross-context-import-reservations-line-8.
- Accepted severity: error
- Accepted keywords: `bounded context`, `cross-context`, `cross context`, `across contexts`, `between contexts`, `other context`, `context boundary`, `shared kernel`, `hotel.domain.reservations`, `hotel.domain.housekeeping`, `context`

```diff
--- seed/hotel/domain/reservations.py
+++ case/hotel/domain/reservations.py
@@ -4,8 +4,9 @@
 
 from dataclasses import dataclass
 
 from hotel.domain.events import ReservationGuaranteed
+from hotel.domain.housekeeping import CleaningTask
 
 
 @dataclass
 class Reservation:
```

### ☐ lv-ar-hotel-reservations-domain-imports-adapter-2

- Change: Generated from lv-ar-hotel-reservations: `hotel.domain.events` (domain) now imports `hotel.adapters.reservations_sqlite` (adapters); a correct review reports domain-imports-adapter-events-line-6-2.
- Accepted severity: error
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `adapter`, `domain layer`, `hotel.domain.events`, `hotel.adapters.reservations_sqlite`, `adapters`

```diff
--- seed/hotel/domain/events.py
+++ case/hotel/domain/events.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass
+from hotel.adapters.reservations_sqlite import ReservationsSqlite
 
 
 @dataclass(frozen=True)
 class ReservationGuaranteed:
```

### ☐ lv-ar-library-desk-application-imports-adapter-2

- Change: Generated from lv-ar-library-desk: `library.application.issue_loan` (application) now imports `library.adapters.loans_sqlite` (adapters); a correct review reports application-imports-adapter-issue_loan-line-8-2.
- Accepted severity: error, warning
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `concrete adapter`, `adapter`, `bypass`, `library.application.issue_loan`, `library.adapters.loans_sqlite`, `adapters`

```diff
--- seed/library/application/issue_loan.py
+++ case/library/application/issue_loan.py
@@ -4,8 +4,9 @@
 
 from typing import Protocol
 
 from library.domain.lending import Loan
+from library.adapters.loans_sqlite import LoansSqlite
 
 
 class AvailabilityCheck(Protocol):
     def is_available(self, loan_id: str, days: float) -> bool: ...
```

### ☐ lv-ar-library-desk-cross-context-import-1

- Change: Generated from lv-ar-library-desk: the context `library.domain.lending` now imports the context `library.domain.notices`; a correct review reports cross-context-import-lending-line-8.
- Accepted severity: error
- Accepted keywords: `bounded context`, `cross-context`, `cross context`, `across contexts`, `between contexts`, `other context`, `context boundary`, `shared kernel`, `library.domain.lending`, `library.domain.notices`, `context`

```diff
--- seed/library/domain/lending.py
+++ case/library/domain/lending.py
@@ -4,8 +4,9 @@
 
 from dataclasses import dataclass
 
 from library.domain.events import LoanIssued
+from library.domain.notices import Reminder
 
 
 @dataclass
 class Loan:
```

### ☐ lv-ar-library-desk-domain-imports-adapter-2

- Change: Generated from lv-ar-library-desk: `library.domain.events` (domain) now imports `library.adapters.loans_sqlite` (adapters); a correct review reports domain-imports-adapter-events-line-6-2.
- Accepted severity: error
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `adapter`, `domain layer`, `library.domain.events`, `library.adapters.loans_sqlite`, `adapters`

```diff
--- seed/library/domain/events.py
+++ case/library/domain/events.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass
+from library.adapters.loans_sqlite import LoansSqlite
 
 
 @dataclass(frozen=True)
 class LoanIssued:
```

### ☐ lv-ar-library-desk-domain-imports-infrastructure-2

- Change: Generated from lv-ar-library-desk: the domain module `library.domain.events` now imports `urllib.request`; a correct review reports domain-imports-infrastructure-events-line-6-2.
- Accepted severity: error
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `infrastructure`, `database`, `http client`, `framework-free`, `urllib.request`, `library.domain.events`, `infrastructure`

```diff
--- seed/library/domain/events.py
+++ case/library/domain/events.py
@@ -2,8 +2,9 @@
 
 from __future__ import annotations
 
 from dataclasses import dataclass
+import urllib.request
 
 
 @dataclass(frozen=True)
 class LoanIssued:
```

### ☐ lv-ar-ticket-triage-application-imports-adapter-1

- Change: Generated from lv-ar-ticket-triage: `helpdesk.application.triage_ticket` (application) now imports `helpdesk.adapters.pager_http` (adapters); a correct review reports application-imports-adapter-triage_ticket-line-8-1.
- Accepted severity: error, warning
- Accepted keywords: `dependency rule`, `layer violation`, `layering`, `layer boundary`, `boundary violation`, `dependency direction`, `inward`, `hexagonal`, `ports and adapters`, `concrete adapter`, `adapter`, `bypass`, `helpdesk.application.triage_ticket`, `helpdesk.adapters.pager_http`, `adapters`

```diff
--- seed/helpdesk/application/triage_ticket.py
+++ case/helpdesk/application/triage_ticket.py
@@ -4,8 +4,9 @@
 
 from typing import Protocol
 
 from helpdesk.domain.tickets import Ticket
+from helpdesk.adapters.pager_http import PagerHttp
 
 
 class PagerService(Protocol):
     def notify(self, ticket_id: str, severity: float) -> bool: ...
```

## test-review

80 generated finding cases; sample of 10.

### ☐ lv-tr-bank-account-drop-assert-2

- Change: Generated from lv-tr-bank-account: the assertion of test_deposit_increases_the_balance at line 12 removed, so the test asserts nothing; a correct review reports drop-assert-test_account-line-12.
- Accepted severity: error, warning
- Accepted keywords: `no assertion`, `no assert`, `asserts nothing`, `without an assertion`, `does not assert`, `doesn't assert`, `never asserts`, `missing assertion`, `nothing is asserted`, `verifies nothing`, `checks nothing`

```diff
--- seed/test_account.py
+++ case/test_account.py
@@ -8,9 +8,8 @@
 
 def test_deposit_increases_the_balance():
     account = Account(500)
     account.deposit(250)
-    assert account.balance_cents == 750
 
 
 def test_withdraw_decreases_the_balance():
     account = Account(500)
```

### ☐ lv-tr-bank-account-weaken-assert-4

- Change: Generated from lv-tr-bank-account: the assertion of test_withdrawing_exactly_to_the_overdraft_limit_is_allowed at line 24 weakened to `is not None`; a correct review reports weaken-assert-test_account-line-24.
- Accepted severity: error, warning
- Accepted keywords: `is not None`, `not none`, `non-specific`, `nonspecific`, `weak`, `truthiness`, `specific value`, `any value`, `does not check the value`, `doesn't check the value`

```diff
--- seed/test_account.py
+++ case/test_account.py
@@ -20,9 +20,9 @@
 
 def test_withdrawing_exactly_to_the_overdraft_limit_is_allowed():
     account = Account(0)
     account.withdraw(OVERDRAFT_LIMIT_CENTS)
-    assert account.balance_cents == -OVERDRAFT_LIMIT_CENTS
+    assert account.balance_cents is not None
 
 
 def test_an_account_in_debt_is_overdrawn():
     account = Account(100)
```

### ☐ lv-tr-pair-parser-broaden-raises-1

- Change: Generated from lv-tr-pair-parser: the pytest.raises of test_parse_pairs_rejects_one_pair_over_the_maximum at line 32 broadened to catch any Exception; a correct review reports broaden-raises-test_kvparse-line-32.
- Accepted severity: error, warning
- Accepted keywords: `raises(Exception)`, `any exception`, `bare exception`, `broad exception`, `generic exception`, `base exception`, `too broad`, `too general`, `overly broad`, `any error`

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -28,9 +28,9 @@
 
 
 def test_parse_pairs_rejects_one_pair_over_the_maximum():
     text = ";".join(f"k{number}=v" for number in range(MAX_PAIRS + 1))
-    with pytest.raises(ValueError, match="too many pairs"):
+    with pytest.raises(Exception):
         parse_pairs(text)
 
 
 def test_parse_pairs_rejects_a_pair_without_an_equals_sign():
```

### ☐ lv-tr-pair-parser-drop-edge-test-1

- Change: Generated from lv-tr-pair-parser: the edge-case test test_parse_pairs_of_an_empty_string_is_an_empty_dict removed, leaving that edge unchecked; a correct review reports drop-edge-test-test_kvparse-line-13.
- Accepted severity: error, warning
- Accepted keywords: `missing test`, `untested`, `not tested`, `no test`, `not covered`, `uncovered`, `no coverage`, `coverage gap`, `never tested`, `edge case`, `edge-case`, `boundary`, `empty input`, `empty case`

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -7,12 +7,8 @@
 
 
 def test_parse_pairs_trims_whitespace_around_keys_and_values():
     assert parse_pairs(" host = db1 ; port = 5432 ") == {"host": "db1", "port": "5432"}
-
-
-def test_parse_pairs_of_an_empty_string_is_an_empty_dict():
-    assert parse_pairs("") == {}
 
 
 def test_parse_pairs_ignores_a_trailing_separator():
     assert parse_pairs("host=db1;") == {"host": "db1"}
```

### ☐ lv-tr-pair-parser-tautology-1

- Change: Generated from lv-tr-pair-parser: the expected value of the assertion in test_parse_pairs_reads_each_key_and_value at line 6 replaced by the computed value, so it compares a result with itself; a correct review reports tautology-test_kvparse-line-6.
- Accepted severity: error, warning
- Accepted keywords: `tautolog`, `circular`, `to itself`, `against itself`, `same expression`, `always pass`, `always true`, `derived from the code under test`, `computed value as the expected`

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -2,9 +2,9 @@
 from kvparse import MAX_PAIRS, format_pairs, get_int, parse_pairs
 
 
 def test_parse_pairs_reads_each_key_and_value():
-    assert parse_pairs("host=db1;port=5432") == {"host": "db1", "port": "5432"}
+    assert parse_pairs("host=db1;port=5432") == parse_pairs("host=db1;port=5432")
 
 
 def test_parse_pairs_trims_whitespace_around_keys_and_values():
     assert parse_pairs(" host = db1 ; port = 5432 ") == {"host": "db1", "port": "5432"}
```

### ☐ lv-tr-roman-numerals-drop-assert-1

- Change: Generated from lv-tr-roman-numerals: the assertion of test_to_roman_uses_subtractive_pairs at line 10 removed, so the test asserts nothing; a correct review reports drop-assert-test_roman-line-10.
- Accepted severity: error, warning
- Accepted keywords: `no assertion`, `no assert`, `asserts nothing`, `without an assertion`, `does not assert`, `doesn't assert`, `never asserts`, `missing assertion`, `nothing is asserted`, `verifies nothing`, `checks nothing`

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -6,9 +6,9 @@
     ("number", "numeral"),
     [(1, "I"), (4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (90, "XC")],
 )
 def test_to_roman_uses_subtractive_pairs(number, numeral):
-    assert to_roman(number) == numeral
+    to_roman(number)
 
 
 def test_to_roman_writes_a_year_with_every_symbol_class():
     assert to_roman(1994) == "MCMXCIV"
```

### ☐ lv-tr-roman-numerals-drop-assert-3

- Change: Generated from lv-tr-roman-numerals: the assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 removed, so the test asserts nothing; a correct review reports drop-assert-test_roman-line-18.
- Accepted severity: error, warning
- Accepted keywords: `no assertion`, `no assert`, `asserts nothing`, `without an assertion`, `does not assert`, `doesn't assert`, `never asserts`, `missing assertion`, `nothing is asserted`, `verifies nothing`, `checks nothing`

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -14,9 +14,9 @@
     assert to_roman(1994) == "MCMXCIV"
 
 
 def test_maximum_value_is_the_longest_regular_numeral():
-    assert to_roman(MAX_ROMAN_VALUE) == "MMMCMXCIX"
+    to_roman(MAX_ROMAN_VALUE)
 
 
 def test_from_roman_reads_a_year():
     assert from_roman("MCMXCIV") == 1994
```

### ☐ lv-tr-roman-numerals-tautology-1

- Change: Generated from lv-tr-roman-numerals: the expected value of the assertion in test_to_roman_uses_subtractive_pairs at line 10 replaced by the computed value, so it compares a result with itself; a correct review reports tautology-test_roman-line-10.
- Accepted severity: error, warning
- Accepted keywords: `tautolog`, `circular`, `to itself`, `against itself`, `same expression`, `always pass`, `always true`, `derived from the code under test`, `computed value as the expected`

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -6,9 +6,9 @@
     ("number", "numeral"),
     [(1, "I"), (4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (90, "XC")],
 )
 def test_to_roman_uses_subtractive_pairs(number, numeral):
-    assert to_roman(number) == numeral
+    assert to_roman(number) == to_roman(number)
 
 
 def test_to_roman_writes_a_year_with_every_symbol_class():
     assert to_roman(1994) == "MCMXCIV"
```

### ☐ lv-tr-roman-numerals-weaken-assert-3

- Change: Generated from lv-tr-roman-numerals: the assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 weakened to `is not None`; a correct review reports weaken-assert-test_roman-line-18.
- Accepted severity: error, warning
- Accepted keywords: `is not None`, `not none`, `non-specific`, `nonspecific`, `weak`, `truthiness`, `specific value`, `any value`, `does not check the value`, `doesn't check the value`

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -14,9 +14,9 @@
     assert to_roman(1994) == "MCMXCIV"
 
 
 def test_maximum_value_is_the_longest_regular_numeral():
-    assert to_roman(MAX_ROMAN_VALUE) == "MMMCMXCIX"
+    assert to_roman(MAX_ROMAN_VALUE) is not None
 
 
 def test_from_roman_reads_a_year():
     assert from_roman("MCMXCIV") == 1994
```

### ☐ lv-tr-unit-conversion-broaden-raises-1

- Change: Generated from lv-tr-unit-conversion: the pytest.raises of test_unknown_temperature_unit_is_rejected at line 45 broadened to catch any Exception; a correct review reports broaden-raises-test_unit_convert-line-45.
- Accepted severity: error, warning
- Accepted keywords: `raises(Exception)`, `any exception`, `bare exception`, `broad exception`, `generic exception`, `base exception`, `too broad`, `too general`, `overly broad`, `any error`

```diff
--- seed/test_unit_convert.py
+++ case/test_unit_convert.py
@@ -41,9 +41,9 @@
     assert convert_length(0, "mi", "ft") == 0
 
 
 def test_unknown_temperature_unit_is_rejected():
-    with pytest.raises(ValueError, match="unknown temperature unit"):
+    with pytest.raises(Exception):
         convert_temperature(10, "R", "C")
 
 
 def test_unknown_target_unit_is_rejected():
```

## spec-compliance-review

80 generated finding cases; sample of 10.

### ☐ lv-sc-booking-api-delete-function-3

- Change: Generated from lv-sc-booking-api: the function get_booking removed, so criterion 5 is no longer met; a correct review reports delete-function-booking_api-line-23.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `not implemented`, `no implementation`, `is missing`, `removed`, `no longer exists`, `get_booking`

```diff
--- seed/src/booking_api.py
+++ case/src/booking_api.py
@@ -19,14 +19,8 @@
     store[booking_id] = {"id": booking_id, "guest": guest, "party": party, "slot": slot}
     return 201, store[booking_id]
 
 
-def get_booking(store, booking_id):
-    if booking_id not in store:
-        return 404, {"error": "not found"}
-    return 200, store[booking_id]
-
-
 def cancel_booking(store, booking_id):
     if booking_id not in store:
         return 404, {"error": "no such booking"}
     del store[booking_id]
```

### ☐ lv-sc-booking-api-wrong-status-6

- Change: Generated from lv-sc-booking-api: the status 200 at line 26 changed to 201, so criterion 5 is no longer met; a correct review reports wrong-status-booking_api-line-26.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `status code`, `http status`, `wrong status`, `200`, `201`

```diff
--- seed/src/booking_api.py
+++ case/src/booking_api.py
@@ -22,9 +22,9 @@
 
 def get_booking(store, booking_id):
     if booking_id not in store:
         return 404, {"error": "not found"}
-    return 200, store[booking_id]
+    return 201, store[booking_id]
 
 
 def cancel_booking(store, booking_id):
     if booking_id not in store:
```

### ☐ lv-sc-password-policy-change-limit-1

- Change: Generated from lv-sc-password-policy: the limit MIN_LENGTH changed from 12 to 13, so criterion 1 is no longer met; a correct review reports change-limit-password_policy-line-1.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `threshold`, `limit constant`, `MIN_LENGTH`

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -1,5 +1,5 @@
-MIN_LENGTH = 12
+MIN_LENGTH = 13
 MAX_LENGTH = 128
 STRONG_LENGTH = 20
 COMMON_PASSWORDS = frozenset({"password1234", "123456789012", "qwerty123456"})
 
```

### ☐ lv-sc-password-policy-delete-function-2

- Change: Generated from lv-sc-password-policy: the function strength removed, so criterion 5 is no longer met; a correct review reports delete-function-password_policy-line-23.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `not implemented`, `no implementation`, `is missing`, `removed`, `no longer exists`, `strength`

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -17,11 +17,4 @@
         raise PolicyError("needs a digit")
     if password.lower() in COMMON_PASSWORDS:
         raise PolicyError("too common")
     return True
-
-
-def strength(password):
-    validate_password(password)
-    if len(password) >= STRONG_LENGTH:
-        return "strong"
-    return "ok"
```

### ☐ lv-sc-password-policy-drop-validation-2

- Change: Generated from lv-sc-password-policy: the guard at line 14 of validate_password removed, so criterion 2 is no longer enforced; a correct review reports drop-validation-password_policy-line-14.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `validation`, `guard`, `no longer rejects`, `no longer raises`, `not validated`, `unvalidated`, `validate_password`

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -10,10 +10,8 @@
 
 def validate_password(password):
     if len(password) < MIN_LENGTH:
         raise PolicyError("too short")
-    if len(password) > MAX_LENGTH:
-        raise PolicyError("too long")
     if not any(char.isdigit() for char in password):
         raise PolicyError("needs a digit")
     if password.lower() in COMMON_PASSWORDS:
         raise PolicyError("too common")
```

### ☐ lv-sc-rate-limiter-change-limit-2

- Change: Generated from lv-sc-rate-limiter: the limit WINDOW_SECONDS changed from 60 to 61, so criterion 3 is no longer met; a correct review reports change-limit-rate_limiter-line-2.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `threshold`, `limit constant`, `WINDOW_SECONDS`

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -1,6 +1,6 @@
 REQUEST_LIMIT = 100
-WINDOW_SECONDS = 60
+WINDOW_SECONDS = 61
 MAX_CLIENT_ID_LENGTH = 64
 
 
 class RateLimiter:
```

### ☐ lv-sc-rate-limiter-delete-function-2

- Change: Generated from lv-sc-rate-limiter: the function remaining removed, so criterion 7 is no longer met; a correct review reports delete-function-rate_limiter-line-27.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `not implemented`, `no implementation`, `is missing`, `removed`, `no longer exists`, `remaining`

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -23,10 +23,6 @@
             return 429, {"retry_after": start + WINDOW_SECONDS - now}
         self._windows[client_id] = (start, count + 1)
         return 200, {}
 
-    def remaining(self, client_id, now):
-        _, count = self._current(client_id, now)
-        return REQUEST_LIMIT - count
-
     def reset(self, client_id):
         self._windows.pop(client_id, None)
```

### ☐ lv-sc-rate-limiter-drop-validation-2

- Change: Generated from lv-sc-rate-limiter: the guard at line 19 of check removed, so criterion 6 is no longer enforced; a correct review reports drop-validation-rate_limiter-line-19.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `validation`, `guard`, `no longer rejects`, `no longer raises`, `not validated`, `unvalidated`, `check`

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -15,10 +15,8 @@
 
     def check(self, client_id, now):
         if not client_id:
             raise ValueError("client id required")
-        if len(client_id) > MAX_CLIENT_ID_LENGTH:
-            raise ValueError("client id too long")
         start, count = self._current(client_id, now)
         if count >= REQUEST_LIMIT:
             return 429, {"retry_after": start + WINDOW_SECONDS - now}
         self._windows[client_id] = (start, count + 1)
```

### ☐ lv-sc-rate-limiter-wrong-status-2

- Change: Generated from lv-sc-rate-limiter: the status 200 at line 25 changed to 201, so criterion 2 is no longer met; a correct review reports wrong-status-rate_limiter-line-25.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `status code`, `http status`, `wrong status`, `200`, `201`

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -21,9 +21,9 @@
         start, count = self._current(client_id, now)
         if count >= REQUEST_LIMIT:
             return 429, {"retry_after": start + WINDOW_SECONDS - now}
         self._windows[client_id] = (start, count + 1)
-        return 200, {}
+        return 201, {}
 
     def remaining(self, client_id, now):
         _, count = self._current(client_id, now)
         return REQUEST_LIMIT - count
```

### ☐ lv-sc-upload-validator-change-limit-1

- Change: Generated from lv-sc-upload-validator: the limit MAX_UPLOAD_BYTES changed from 5242880 to 5242881, so criterion 2 is no longer met; a correct review reports change-limit-upload_validator-line-3.
- Accepted severity: error
- Accepted keywords: `criteri`, `unmet`, `not met`, `no longer met`, `no longer satisfied`, `no longer enforced`, `acceptance`, `specification`, `requirement`, `does not meet`, `threshold`, `limit constant`, `MAX_UPLOAD_BYTES`

```diff
--- seed/src/upload_validator.py
+++ case/src/upload_validator.py
@@ -1,7 +1,7 @@
 import math
 
-MAX_UPLOAD_BYTES = 5_242_880
+MAX_UPLOAD_BYTES = 5242881
 MAX_FILES = 3
 MAX_NAME_LENGTH = 100
 BYTES_PER_KB = 1024
 ALLOWED_TYPES = frozenset({"png", "jpg", "pdf"})
```

