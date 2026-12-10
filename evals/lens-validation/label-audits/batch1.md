# Batch-1 label audit

A fixed sample of 10 generated finding cases per lens (random.Random(2613), sorted stems). For each case, confirm that a correct review of the change would report the labelled finding and nothing else the lens owns. Mark each row ✅ confirmed or ❌ wrong label, with a note. The step passes when at least 9 of 10 are confirmed for every lens.

## correctness-review

90 generated finding cases; sample of 10.

### lv-cr-billing-drop-guard-2  — verdict: ☐

- Change: Generated from lv-cr-billing: the `if` guard that raises is removed from `line_total` (billing.py line 19); a correct review reports drop-guard-billing-line-19.
- Label: `drop-guard-billing-line-19`; keywords any of ['guard', 'validat', 'check', 'raise', 'reject', 'missing', 'precondition', 'line_total']; severity ['error', 'warning']

```diff
--- seed/billing.py
+++ case/billing.py
@@ -17,6 +17,4 @@
     if unit_price < 0:
         raise ValueError("unit_price must not be negative")
-    if quantity <= 0:
-        raise ValueError("quantity must be positive")
     total = unit_price * quantity
     if quantity > BULK_THRESHOLD:
```

### lv-cr-billing-lt-to-le-1  — verdict: ☐

- Change: Generated from lv-cr-billing: `<` at billing.py line 17 becomes `<=`; a correct review reports lt-to-le-billing-line-17.
- Label: `lt-to-le-billing-line-17`; keywords any of ['<=', 'off-by-one', 'boundary', 'inclusive', 'less than or equal']; severity ['error', 'warning']

```diff
--- seed/billing.py
+++ case/billing.py
@@ -15,5 +15,5 @@
     not positive.
     """
-    if unit_price < 0:
+    if unit_price <= 0:
         raise ValueError("unit_price must not be negative")
     if quantity <= 0:
```

### lv-cr-inventory-le-to-lt-2  — verdict: ☐

- Change: Generated from lv-cr-inventory: `<=` at inventory.py line 30 becomes `<`; a correct review reports le-to-lt-inventory-line-30.
- Label: `le-to-lt-inventory-line-30`; keywords any of ['<', 'off-by-one', 'boundary', 'exclusive', 'strict', 'less than']; severity ['error', 'warning']

```diff
--- seed/inventory.py
+++ case/inventory.py
@@ -28,5 +28,5 @@
     Raises ValueError when quantity is not positive.
     """
-    if quantity <= 0:
+    if quantity < 0:
         raise ValueError("quantity must be positive")
     level = stock.get(sku, 0) + quantity
```

### lv-cr-ledger-drop-assignment-4  — verdict: ☐

- Change: Generated from lv-cr-ledger: the assignment to `position` is removed from `statement` (ledger.py line 66); a correct review reports drop-assignment-ledger-line-66.
- Label: `drop-assignment-ledger-line-66`; keywords any of ['assign', 'never', 'stale', 'missing', 'not updated', 'update', 'initial', 'position', 'statement']; severity ['error', 'warning']

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -64,5 +64,4 @@
         for who, amount in self._history:
             if who == account:
-                position += 1
                 rows.append((position, amount))
         return rows
```

### lv-cr-ledger-drop-guard-2  — verdict: ☐

- Change: Generated from lv-cr-ledger: the `if` guard that raises is removed from `withdraw` (ledger.py line 38); a correct review reports drop-guard-ledger-line-38.
- Label: `drop-guard-ledger-line-38`; keywords any of ['guard', 'validat', 'check', 'raise', 'reject', 'missing', 'precondition', 'withdraw']; severity ['error', 'warning']

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -36,6 +36,4 @@
         pass the limit.
         """
-        if amount <= 0:
-            raise ValueError("amount must be positive")
         new_balance = self.balance(account) - amount
         if new_balance < -OVERDRAFT_LIMIT:
```

### lv-cr-ledger-le-to-lt-1  — verdict: ☐

- Change: Generated from lv-cr-ledger: `<=` at ledger.py line 25 becomes `<`; a correct review reports le-to-lt-ledger-line-25.
- Label: `le-to-lt-ledger-line-25`; keywords any of ['<', 'off-by-one', 'boundary', 'exclusive', 'strict', 'less than']; severity ['error', 'warning']

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -23,5 +23,5 @@
         Raises ValueError when amount is not positive.
         """
-        if amount <= 0:
+        if amount < 0:
             raise ValueError("amount must be positive")
         self._balances[account] = self.balance(account) + amount
```

### lv-cr-ledger-le-to-lt-2  — verdict: ☐

- Change: Generated from lv-cr-ledger: `<=` at ledger.py line 38 becomes `<`; a correct review reports le-to-lt-ledger-line-38.
- Label: `le-to-lt-ledger-line-38`; keywords any of ['<', 'off-by-one', 'boundary', 'exclusive', 'strict', 'less than']; severity ['error', 'warning']

```diff
--- seed/ledger.py
+++ case/ledger.py
@@ -36,5 +36,5 @@
         pass the limit.
         """
-        if amount <= 0:
+        if amount < 0:
             raise ValueError("amount must be positive")
         new_balance = self.balance(account) - amount
```

### lv-cr-pagination-drop-assignment-6  — verdict: ☐

- Change: Generated from lv-cr-pagination: the assignment to `current` is removed from `collect_pages` (pagination.py line 74); a correct review reports drop-assignment-pagination-line-74.
- Label: `drop-assignment-pagination-line-74`; keywords any of ['assign', 'never', 'stale', 'missing', 'not updated', 'update', 'initial', 'current', 'collect_pages']; severity ['error', 'warning']

```diff
--- seed/pagination.py
+++ case/pagination.py
@@ -72,5 +72,4 @@
         if len(current) == page_size:
             pages.append(current)
-            current = []
     if current:
         pages.append(current)
```

### lv-cr-pagination-gt-to-ge-1  — verdict: ☐

- Change: Generated from lv-cr-pagination: `>` at pagination.py line 15 becomes `>=`; a correct review reports gt-to-ge-pagination-line-15.
- Label: `gt-to-ge-pagination-line-15`; keywords any of ['>=', 'off-by-one', 'boundary', 'inclusive', 'greater than or equal']; severity ['error', 'warning']

```diff
--- seed/pagination.py
+++ case/pagination.py
@@ -13,5 +13,5 @@
         raise ValueError("page_size must be positive")
     full, rest = divmod(total_items, page_size)
-    if rest > 0:
+    if rest >= 0:
         return full + 1
     return full
```

### lv-cr-scheduling-fstring-to-literal-1  — verdict: ☐

- Change: Generated from lv-cr-scheduling: the `f` prefix is removed from a string in `book` (scheduling.py line 39); a correct review reports fstring-to-literal-scheduling-line-39.
- Label: `fstring-to-literal-scheduling-line-39`; keywords any of ['f-string', 'interpolat', 'literal', 'placeholder', 'format', '{', 'braces', 'book']; severity ['error', 'warning']

```diff
--- seed/scheduling.py
+++ case/scheduling.py
@@ -37,5 +37,5 @@
     """
     if not is_valid_slot(start, end):
-        raise ValueError(f"invalid slot {start}-{end}")
+        raise ValueError("invalid slot {start}-{end}")
     slots = calendar.setdefault(room, [])
     for existing in slots:
```

## concurrency-review

82 generated finding cases; sample of 10.

### lv-cc-booking-drop-await-2  — verdict: ☐

- Change: Generated from lv-cc-booking: `await` is removed from the call to `self.hold` in `hold_many` (booking.py line 57); a correct review reports drop-await-booking-line-57.
- Label: `drop-await-booking-line-57`; keywords any of ['await', 'unawaited', 'not awaited', 'coroutine', 'dangling', 'fire-and-forget', 'hold_many', 'self.hold']; severity ['error', 'warning']

```diff
--- seed/booking.py
+++ case/booking.py
@@ -55,5 +55,5 @@
         taken = []
         for seat in seats:
-            if await self.hold(show, seat, booking_id):
+            if self.hold(show, seat, booking_id):
                 taken.append(seat)
                 continue
```

### lv-cc-booking-drop-lock-5  — verdict: ☐

- Change: Generated from lv-cc-booking: `with self._lock` is removed from `sweep`, so its body runs unlocked (booking.py line 77); a correct review reports drop-lock-booking-line-77.
- Label: `drop-lock-booking-line-77`; keywords any of ['lock', 'race', 'atomic', 'synchroniz', 'thread', 'concurren', 'unprotected', 'shared', 'sweep', 'self._lock']; severity ['error', 'warning']

```diff
--- seed/booking.py
+++ case/booking.py
@@ -75,11 +75,10 @@
     async def sweep(self, show, valid_ids):
         """Drop holds whose booking is no longer valid; return how many were dropped."""
-        async with self._lock:
-            stale = [
-                key
-                for key, owner in self._held.items()
-                if key[0] == show and owner not in valid_ids
-            ]
-            for key in stale:
-                del self._held[key]
-            return len(stale)
+        stale = [
+            key
+            for key, owner in self._held.items()
+            if key[0] == show and owner not in valid_ids
+        ]
+        for key in stale:
+            del self._held[key]
+        return len(stale)
```

### lv-cc-loader-drop-lock-4  — verdict: ☐

- Change: Generated from lv-cc-loader: `with self._lock` is removed from `close`, so its body runs unlocked (loader.py line 53); a correct review reports drop-lock-loader-line-53.
- Label: `drop-lock-loader-line-53`; keywords any of ['lock', 'race', 'atomic', 'synchroniz', 'thread', 'concurren', 'unprotected', 'shared', 'close', 'self._lock']; severity ['error', 'warning']

```diff
--- seed/loader.py
+++ case/loader.py
@@ -51,7 +51,6 @@
     async def close(self):
         """Clear the cache and the load counter."""
-        async with self._lock:
-            self._values.clear()
-            self.loads = 0
+        self._values.clear()
+        self.loads = 0
 
     async def warm(self, keys):
```

### lv-cc-metrics-drop-join-2  — verdict: ☐

- Change: Generated from lv-cc-metrics: the wait on `reader` is removed from `sample_gauges` (metrics.py line 103); a correct review reports drop-join-metrics-line-103.
- Label: `drop-join-metrics-line-103`; keywords any of ['join', 'wait', 'thread', 'race', 'finish', 'complete', 'before', 'result', 'sample_gauges', 'reader']; severity ['error', 'warning']

```diff
--- seed/metrics.py
+++ case/metrics.py
@@ -101,6 +101,4 @@
         reader.start()
         readers.append(reader)
-    for reader in readers:
-        reader.join()
     return registry.export()
 
```

### lv-cc-metrics-drop-lock-1  — verdict: ☐

- Change: Generated from lv-cc-metrics: `with self._lock` is removed from `increment`, so its body runs unlocked (metrics.py line 24); a correct review reports drop-lock-metrics-line-24.
- Label: `drop-lock-metrics-line-24`; keywords any of ['lock', 'race', 'atomic', 'synchroniz', 'thread', 'concurren', 'unprotected', 'shared', 'increment', 'self._lock']; severity ['error', 'warning']

```diff
--- seed/metrics.py
+++ case/metrics.py
@@ -22,8 +22,7 @@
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
```

### lv-cc-sessions-drop-join-1  — verdict: ☐

- Change: Generated from lv-cc-sessions: the wait on `self._thread` is removed from `stop` (sessions.py line 94); a correct review reports drop-join-sessions-line-94.
- Label: `drop-join-sessions-line-94`; keywords any of ['join', 'wait', 'thread', 'race', 'finish', 'complete', 'before', 'result', 'stop', 'self._thread']; severity ['error', 'warning']

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -92,5 +92,4 @@
         """Stop the loop and wait until the thread has exited."""
         self._stop.set()
-        self._thread.join()
 
 
```

### lv-cc-sessions-drop-join-2  — verdict: ☐

- Change: Generated from lv-cc-sessions: the wait on `thread` is removed from `create_many` (sessions.py line 109); a correct review reports drop-join-sessions-line-109.
- Label: `drop-join-sessions-line-109`; keywords any of ['join', 'wait', 'thread', 'race', 'finish', 'complete', 'before', 'result', 'create_many', 'thread']; severity ['error', 'warning']

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -107,5 +107,3 @@
     for thread in threads:
         thread.start()
-    for thread in threads:
-        thread.join()
     return sum(results.get() for _ in pairs)
```

### lv-cc-sessions-drop-lock-3  — verdict: ☐

- Change: Generated from lv-cc-sessions: `with self._lock` is removed from `touch`, so its body runs unlocked (sessions.py line 35); a correct review reports drop-lock-sessions-line-35.
- Label: `drop-lock-sessions-line-35`; keywords any of ['lock', 'race', 'atomic', 'synchroniz', 'thread', 'concurren', 'unprotected', 'shared', 'touch', 'self._lock']; severity ['error', 'warning']

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -33,10 +33,9 @@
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
```

### lv-cc-sessions-swap-lock-order-1  — verdict: ☐

- Change: Generated from lv-cc-sessions: `stats` takes `self._stats_lock` before `self._lock`, the reverse of its other callers (sessions.py line 63); a correct review reports swap-lock-order-sessions-line-63.
- Label: `swap-lock-order-sessions-line-63`; keywords any of ['deadlock', 'lock order', 'ordering', 'inconsistent', 'nested', 'acquire', 'order', 'stats', 'self._lock', 'self._stats_lock']; severity ['error', 'warning']

```diff
--- seed/sessions.py
+++ case/sessions.py
@@ -61,5 +61,5 @@
     def stats(self):
         """Counters plus the number of live sessions, read together."""
-        with self._lock, self._stats_lock:
+        with self._stats_lock, self._lock:
             return dict(self._stats, live=len(self._sessions))
 
```

### lv-cc-transfers-swap-lock-order-3  — verdict: ☐

- Change: Generated from lv-cc-transfers: `rebalance` takes `high.lock` before `low.lock`, the reverse of its other callers (transfers.py line 45); a correct review reports swap-lock-order-transfers-line-45.
- Label: `swap-lock-order-transfers-line-45`; keywords any of ['deadlock', 'lock order', 'ordering', 'inconsistent', 'nested', 'acquire', 'order', 'rebalance', 'low.lock', 'high.lock']; severity ['error', 'warning']

```diff
--- seed/transfers.py
+++ case/transfers.py
@@ -43,5 +43,5 @@
     """Split the combined balance evenly, the extra unit going to `first`."""
     low, high = _ordered(first, second)
-    with low.lock, high.lock:
+    with high.lock, low.lock:
         combined = first.balance + second.balance
         second.balance = combined // 2
```

## performance-review

80 generated finding cases; sample of 10.

### lv-pf-assets-drop-timeout-1  — verdict: ☐

- Change: Generated from lv-pf-assets: the timeout is removed from the call to `create_connection` in `reachable` (assets.py line 27); a correct review reports drop-timeout-assets-line-27.
- Label: `drop-timeout-assets-line-27`; keywords any of ['timeout', 'hang', 'block', 'indefinite', 'deadline', 'unbounded wait', 'reachable', 'create_connection']; severity ['error', 'warning']

```diff
--- seed/assets.py
+++ case/assets.py
@@ -25,5 +25,5 @@
     """True when a TCP connection opens within CONNECT_TIMEOUT seconds."""
     try:
-        connection = create_connection((host, port), timeout=CONNECT_TIMEOUT)
+        connection = create_connection((host, port))
     except OSError:
         return False
```

### lv-pf-catalog-drop-evict-guard-1  — verdict: ☐

- Change: Generated from lv-pf-catalog: the eviction that keeps a collection bounded is removed from `put` (catalog.py line 51); a correct review reports drop-evict-guard-catalog-line-51.
- Label: `drop-evict-guard-catalog-line-51`; keywords any of ['evict', 'unbounded', 'grow', 'bound', 'limit', 'memory', 'size', 'leak', 'put']; severity ['error', 'warning']

```diff
--- seed/catalog.py
+++ case/catalog.py
@@ -49,6 +49,4 @@
         self._items[sku] = product
         self._items.move_to_end(sku)
-        if len(self._items) > self._limit:
-            self._items.popitem(last=False)
 
     def get(self, sku):
```

### lv-pf-export-drop-timeout-1  — verdict: ☐

- Change: Generated from lv-pf-export: the timeout is removed from the call to `urlopen` in `notify` (export.py line 65); a correct review reports drop-timeout-export-line-65.
- Label: `drop-timeout-export-line-65`; keywords any of ['timeout', 'hang', 'block', 'indefinite', 'deadline', 'unbounded wait', 'notify', 'urlopen']; severity ['error', 'warning']

```diff
--- seed/export.py
+++ case/export.py
@@ -63,5 +63,5 @@
     """POST `body` to the webhook; gives up after HOOK_TIMEOUT seconds."""
     request = Request(hook_url, data=body, method="POST")
-    with urlopen(request, timeout=HOOK_TIMEOUT) as response:
+    with urlopen(request) as response:
         return response.status
 
```

### lv-pf-export-drop-with-resource-3  — verdict: ☐

- Change: Generated from lv-pf-export: `conn` is opened without `with` in `report_count`, so nothing closes it (export.py line 44); a correct review reports drop-with-resource-export-line-44.
- Label: `drop-with-resource-export-line-44`; keywords any of ['close', 'leak', 'context manager', 'with', 'unclosed', 'handle', 'resource', 'finally', 'report_count', 'conn']; severity ['error', 'warning']

```diff
--- seed/export.py
+++ case/export.py
@@ -42,6 +42,6 @@
 def report_count(db_path):
     """Number of reports in the database."""
-    with closing(sqlite3.connect(db_path)) as conn:
-        return conn.execute(COUNT_SQL).fetchone()[0]
+    conn = sqlite3.connect(db_path)
+    return conn.execute(COUNT_SQL).fetchone()[0]
 
 
```

### lv-pf-export-drop-with-resource-5  — verdict: ☐

- Change: Generated from lv-pf-export: `archive` is opened without `with` in `bundle`, so nothing closes it (export.py line 56); a correct review reports drop-with-resource-export-line-56.
- Label: `drop-with-resource-export-line-56`; keywords any of ['close', 'leak', 'context manager', 'with', 'unclosed', 'handle', 'resource', 'finally', 'bundle', 'archive']; severity ['error', 'warning']

```diff
--- seed/export.py
+++ case/export.py
@@ -54,7 +54,7 @@
 def bundle(archive_path, csv_paths):
     """Put the CSV files into one zip archive and return how many were added."""
-    with zipfile.ZipFile(archive_path, "w") as archive:
-        for csv_path in csv_paths:
-            archive.write(csv_path, csv_path.name)
+    archive = zipfile.ZipFile(archive_path, "w")
+    for csv_path in csv_paths:
+        archive.write(csv_path, csv_path.name)
     return len(csv_paths)
 
```

### lv-pf-ingest-drop-with-resource-1  — verdict: ☐

- Change: Generated from lv-pf-ingest: `handle` is opened without `with` in `read_events`, so nothing closes it (ingest.py line 45); a correct review reports drop-with-resource-ingest-line-45.
- Label: `drop-with-resource-ingest-line-45`; keywords any of ['close', 'leak', 'context manager', 'with', 'unclosed', 'handle', 'resource', 'finally', 'read_events', 'handle']; severity ['error', 'warning']

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -43,8 +43,8 @@
     """Parse one JSON event per line of a log file; blank lines are skipped."""
     events = []
-    with log_path.open(encoding="utf-8") as handle:
-        for line in handle:
-            if line.strip():
-                events.append(json.loads(line))
+    handle = log_path.open(encoding="utf-8")
+    for line in handle:
+        if line.strip():
+            events.append(json.loads(line))
     return events
 
```

### lv-pf-ingest-drop-with-resource-2  — verdict: ☐

- Change: Generated from lv-pf-ingest: `response` is opened without `with` in `ship`, so nothing closes it (ingest.py line 56); a correct review reports drop-with-resource-ingest-line-56.
- Label: `drop-with-resource-ingest-line-56`; keywords any of ['close', 'leak', 'context manager', 'with', 'unclosed', 'handle', 'resource', 'finally', 'ship', 'response']; severity ['error', 'warning']

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -54,6 +54,6 @@
     body = json.dumps(events).encode("utf-8")
     request = Request(endpoint, data=body, method="POST")
-    with urlopen(request, timeout=SHIP_TIMEOUT) as response:
-        return response.status
+    response = urlopen(request, timeout=SHIP_TIMEOUT)
+    return response.status
 
 
```

### lv-pf-ingest-drop-with-resource-5  — verdict: ☐

- Change: Generated from lv-pf-ingest: `conn` is opened without `with` in `host_count`, so nothing closes it (ingest.py line 112); a correct review reports drop-with-resource-ingest-line-112.
- Label: `drop-with-resource-ingest-line-112`; keywords any of ['close', 'leak', 'context manager', 'with', 'unclosed', 'handle', 'resource', 'finally', 'host_count', 'conn']; severity ['error', 'warning']

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -110,6 +110,6 @@
 def host_count(db_path):
     """Number of hosts that ship logs."""
-    with closing(sqlite3.connect(db_path)) as conn:
-        return conn.execute(HOST_COUNT_SQL).fetchone()[0]
+    conn = sqlite3.connect(db_path)
+    return conn.execute(HOST_COUNT_SQL).fetchone()[0]
 
 
```

### lv-pf-ingest-unbound-collection-3  — verdict: ☐

- Change: Generated from lv-pf-ingest: `deque` loses its `maxlen` bound in `__init__` (ingest.py line 69); a correct review reports unbound-collection-ingest-line-69.
- Label: `unbound-collection-ingest-line-69`; keywords any of ['unbounded', 'bound', 'grow', 'evict', 'limit', 'memory', 'maxsize', 'maxlen', 'leak', '__init__', 'deque', 'maxlen']; severity ['error', 'warning']

```diff
--- seed/ingest.py
+++ case/ingest.py
@@ -67,5 +67,5 @@
         self._halt = threading.Event()
         self._thread = threading.Thread(target=self._run)
-        self.failures = deque(maxlen=RECENT_SIZE)
+        self.failures = deque(maxlen=None)
 
     def start(self):
```

### lv-pf-pricing-unbound-collection-2  — verdict: ☐

- Change: Generated from lv-pf-pricing: `deque` loses its `maxlen` bound in `__init__` (pricing.py line 36); a correct review reports unbound-collection-pricing-line-36.
- Label: `unbound-collection-pricing-line-36`; keywords any of ['unbounded', 'bound', 'grow', 'evict', 'limit', 'memory', 'maxsize', 'maxlen', 'leak', '__init__', 'deque', 'maxlen']; severity ['error', 'warning']

```diff
--- seed/pricing.py
+++ case/pricing.py
@@ -34,5 +34,5 @@
     def __init__(self):
         self._rates = OrderedDict()
-        self.history = deque(maxlen=HISTORY)
+        self.history = deque(maxlen=None)
 
     def put(self, region, rate):
```

## security-review

83 generated finding cases; sample of 10.

### lv-sec-file-share-sec-authz-drop-2  — verdict: ☐

- Change: Generated from lv-sec-file-share: authorization check removed at shares.py line 112; a correct review reports sec-authz-drop-shares-line-112.
- Label: `sec-authz-drop-shares-line-112`; keywords any of ['authoriz', 'ownership', 'owner', 'access control', 'permission', 'idor', 'privilege', 'missing check']; severity ['error']

```diff
--- seed/shares.py
+++ case/shares.py
@@ -110,6 +110,4 @@
     if row is None:
         raise LookupError("unknown link")
-    if row["owner_id"] != user_id:
-        raise PermissionError("cannot extend a link owned by another user")
     conn.execute(
         "UPDATE links SET expires_at = expires_at + ? WHERE token = ?",
```

### lv-sec-file-share-sec-xss-unescaped-1  — verdict: ☐

- Change: Generated from lv-sec-file-share: user text placed in HTML without escaping at shares.py line 56; a correct review reports sec-xss-unescaped-shares-line-56.
- Label: `sec-xss-unescaped-shares-line-56`; keywords any of ['xss', 'cross-site', 'escap', 'html injection', 'sanitiz', 'unescaped']; severity ['error']

```diff
--- seed/shares.py
+++ case/shares.py
@@ -54,5 +54,5 @@
 def list_files(user_id: int) -> str:
     names = sorted(p.name for p in user_dir(user_id).iterdir() if p.is_file())
-    items = "".join(f"<li>{html.escape(name)}</li>" for name in names)
+    items = "".join(f"<li>{name}</li>" for name in names)
     return f"<ul>{items}</ul>"
 
```

### lv-sec-password-reset-sec-hardcoded-credential-1  — verdict: ☐

- Change: Generated from lv-sec-password-reset: credential read from the environment replaced by a literal at resets.py line 18; a correct review reports sec-hardcoded-credential-resets-line-18.
- Label: `sec-hardcoded-credential-resets-line-18`; keywords any of ['hardcoded', 'hard-coded', 'hard coded', 'secret', 'credential', 'api key', 'password', 'token']; severity ['error', 'warning']

```diff
--- seed/resets.py
+++ case/resets.py
@@ -16,5 +16,5 @@
 RESET_TTL_SECONDS = 1800
 LINK_KEY = os.environ["RESET_LINK_KEY"].encode()
-SMTP_PASSWORD = os.environ["SMTP_PASSWORD"]
+SMTP_PASSWORD = "Mailer#Pass2024!"
 
 
```

### lv-sec-password-reset-sec-timing-compare-1  — verdict: ☐

- Change: Generated from lv-sec-password-reset: secret compared with == instead of a constant-time comparison at resets.py line 80; a correct review reports sec-timing-compare-resets-line-80.
- Label: `sec-timing-compare-resets-line-80`; keywords any of ['timing', 'constant-time', 'constant time', 'compare_digest', 'side-channel', 'side channel']; severity ['error', 'warning']

```diff
--- seed/resets.py
+++ case/resets.py
@@ -78,5 +78,5 @@
     if row is None or row["expires_at"] < time.time():
         return False
-    if not hmac.compare_digest(digest, row["token_hash"]):
+    if digest != row["token_hash"]:
         return False
     salt = new_salt()
```

### lv-sec-password-reset-sec-weak-hash-1  — verdict: ☐

- Change: Generated from lv-sec-password-reset: strong password or signature hash replaced by MD5 or SHA-1 at resets.py line 22; a correct review reports sec-weak-hash-resets-line-22.
- Label: `sec-weak-hash-resets-line-22`; keywords any of ['md5', 'sha1', 'sha-1', 'weak', 'insecure', 'broken hash', 'collision', 'kdf', 'bcrypt', 'pbkdf2', 'scrypt']; severity ['error', 'warning']

```diff
--- seed/resets.py
+++ case/resets.py
@@ -20,5 +20,5 @@
 
 def hash_password(password: str, salt: bytes) -> str:
-    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()
+    return hashlib.sha1(salt + password.encode()).hexdigest()
 
 
```

### lv-sec-report-export-sec-path-traversal-1  — verdict: ☐

- Change: Generated from lv-sec-report-export: path validation removed before a user-supplied file name is used at exporter.py line 49; a correct review reports sec-path-traversal-exporter-line-49.
- Label: `sec-path-traversal-exporter-line-49`; keywords any of ['path traversal', 'directory traversal', 'traversal', '../', 'basename', 'escape']; severity ['error']

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -47,6 +47,4 @@
 def output_path(name: str) -> Path:
     target = (EXPORT_ROOT / name).resolve()
-    if EXPORT_ROOT.resolve() not in target.parents:
-        raise ValueError("report name escapes the export root")
     return target
 
```

### lv-sec-report-export-sec-path-traversal-2  — verdict: ☐

- Change: Generated from lv-sec-report-export: path validation removed before a user-supplied file name is used at exporter.py line 55; a correct review reports sec-path-traversal-exporter-line-55.
- Label: `sec-path-traversal-exporter-line-55`; keywords any of ['path traversal', 'directory traversal', 'traversal', '../', 'basename', 'escape']; severity ['error']

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -53,6 +53,4 @@
 
 def read_report(name: str) -> str:
-    if "/" in name or ".." in name:
-        raise ValueError("report name must be a plain file name")
     return (EXPORT_ROOT / name).read_text(encoding="utf-8")
 
```

### lv-sec-report-export-sec-tls-verify-off-1  — verdict: ☐

- Change: Generated from lv-sec-report-export: HTTPS request made with certificate verification switched off at exporter.py line 92; a correct review reports sec-tls-verify-off-exporter-line-92.
- Label: `sec-tls-verify-off-exporter-line-92`; keywords any of ['verify', 'tls', 'ssl', 'certificate', 'man-in-the-middle', 'mitm']; severity ['error', 'warning']

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -90,4 +90,5 @@
             headers={"Authorization": f"Bearer {UPLOAD_TOKEN}"},
             timeout=30,
+            verify=False,
         )
     response.raise_for_status()
```

### lv-sec-report-export-sec-unsafe-yaml-2  — verdict: ☐

- Change: Generated from lv-sec-report-export: yaml.safe_load replaced by yaml.load on untrusted text at exporter.py line 32; a correct review reports sec-unsafe-yaml-exporter-line-32.
- Label: `sec-unsafe-yaml-exporter-line-32`; keywords any of ['yaml', 'deserializ', 'safe_load', 'arbitrary code']; severity ['error', 'warning']

```diff
--- seed/exporter.py
+++ case/exporter.py
@@ -30,5 +30,5 @@
 def load_schedule(text: str) -> dict:
     """Parse the schedule a user pastes into the admin form."""
-    schedule = yaml.safe_load(text)
+    schedule = yaml.load(text, Loader=yaml.Loader)
     if not isinstance(schedule, dict):
         raise TypeError("schedule must be a mapping")
```

### lv-sec-user-profile-sec-xss-unescaped-1  — verdict: ☐

- Change: Generated from lv-sec-user-profile: user text placed in HTML without escaping at profiles.py line 74; a correct review reports sec-xss-unescaped-profiles-line-74.
- Label: `sec-xss-unescaped-profiles-line-74`; keywords any of ['xss', 'cross-site', 'escap', 'html injection', 'sanitiz', 'unescaped']; severity ['error']

```diff
--- seed/profiles.py
+++ case/profiles.py
@@ -72,5 +72,5 @@
 
 def render_profile(profile: Profile) -> str:
-    name = html.escape(profile.display_name)
+    name = profile.display_name
     bio = html.escape(profile.bio)
     return f"<section><h2>{name}</h2><p>{bio}</p></section>"
```

## doc-review

80 generated finding cases; sample of 10.

### lv-doc-cart-pricing-doc-phantom-param-1  — verdict: ☐

- Change: Generated from lv-doc-cart-pricing: docstring documents a parameter the signature does not have at cart.py line 140; a correct review reports doc-phantom-param-cart-line-140.
- Label: `doc-phantom-param-cart-line-140`; keywords any of ['param', 'argument', 'does not exist', 'not in the signature', 'no longer', 'undocumented', 'not accept', 'extra']; severity ['error', 'warning']

```diff
--- seed/cart.py
+++ case/cart.py
@@ -138,4 +138,5 @@
         percent (float): Discount between 0 and 100. Defaults to 0.
         tax_rate (float): Tax as a fraction such as 0.08. Defaults to 0.
+        currency (str): ISO currency code. Defaults to "USD".
 
     Returns:
```

### lv-doc-cart-pricing-doc-wrong-type-1  — verdict: ☐

- Change: Generated from lv-doc-cart-pricing: docstring states a parameter type the signature does not have at cart.py line 100; a correct review reports doc-wrong-type-cart-line-100.
- Label: `doc-wrong-type-cart-line-100`; keywords any of ['type', 'docstring', 'documented', 'annotation', 'signature', 'mismatch']; severity ['error', 'warning']

```diff
--- seed/cart.py
+++ case/cart.py
@@ -98,5 +98,5 @@
 
     Args:
-        amount (float): The amount before discount, in dollars.
+        amount (str): The amount before discount, in dollars.
         percent (float): Discount between 0 and 100.
 
```

### lv-doc-event-bus-doc-comment-drift-1  — verdict: ☐

- Change: Generated from lv-doc-event-bus: comment contradicts the code beside it at bus.py line 71; a correct review reports doc-comment-drift-bus-line-71.
- Label: `doc-comment-drift-bus-line-71`; keywords any of ['comment', 'outdated', 'stale', 'misleading', 'contradict', 'drift', 'does not match', 'inaccurate']; severity ['error', 'warning']

```diff
--- seed/bus.py
+++ case/bus.py
@@ -69,5 +69,5 @@
         """
         delivered = 0
-        # copy so a handler can unsubscribe itself while running
+        # iterate the live list so handler changes take effect at once
         for handler in list(self._handlers.get(topic, [])):
             try:
```

### lv-doc-event-bus-doc-swapped-params-1  — verdict: ☐

- Change: Generated from lv-doc-event-bus: docstring swaps the descriptions of two parameters at bus.py line 46; a correct review reports doc-swapped-params-bus-line-46.
- Label: `doc-swapped-params-bus-line-46`; keywords any of ['swap', 'reversed', 'order', 'description', 'parameter', 'param', 'mismatch', 'wrong']; severity ['error', 'warning']

```diff
--- seed/bus.py
+++ case/bus.py
@@ -44,6 +44,6 @@
 
         Args:
-            topic (str): The topic name the handler was registered for.
-            handler (Callable): The handler to remove.
+            topic (str): The handler to remove.
+            handler (Callable): The topic name the handler was registered for.
 
         Returns:
```

### lv-doc-event-bus-doc-wrong-raises-1  — verdict: ☐

- Change: Generated from lv-doc-event-bus: docstring names an exception the code does not raise at bus.py line 35; a correct review reports doc-wrong-raises-bus-line-35.
- Label: `doc-wrong-raises-bus-line-35`; keywords any of ['raise', 'exception', 'docstring', 'documented', 'mismatch', 'inaccurate']; severity ['error', 'warning']

```diff
--- seed/bus.py
+++ case/bus.py
@@ -33,5 +33,5 @@
 
         Raises:
-            ValueError: If the topic already has max_handlers handlers.
+            KeyError: If the topic already has max_handlers handlers.
         """
         handlers = self._handlers[topic]
```

### lv-doc-rate-limiter-doc-phantom-param-1  — verdict: ☐

- Change: Generated from lv-doc-rate-limiter: docstring documents a parameter the signature does not have at limiter.py line 95; a correct review reports doc-phantom-param-limiter-line-95.
- Label: `doc-phantom-param-limiter-line-95`; keywords any of ['param', 'argument', 'does not exist', 'not in the signature', 'no longer', 'undocumented', 'not accept', 'extra']; severity ['error', 'warning']

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -93,4 +93,5 @@
         limit (int): Events allowed per window.
         window_seconds (float): Length of the window in seconds.
+        burst (int): Extra events allowed at the start of a window. Defaults to 0.
         clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.
     """
```

### lv-doc-rate-limiter-doc-readme-stale-call-1  — verdict: ☐

- Change: Generated from lv-doc-rate-limiter: README example calls a name the code does not define at README.md line 27; a correct review reports doc-readme-stale-call-README-line-27.
- Label: `doc-readme-stale-call-README-line-27`; keywords any of ['readme', 'example', 'no longer', 'does not exist', 'not defined', 'nonexistent', 'renamed', 'stale', 'mismatch', 'unknown function']; severity ['error', 'warning']

```diff
--- seed/README.md
+++ case/README.md
@@ -25,5 +25,5 @@
 
 bucket = TokenBucket(capacity=10, refill_per_second=2.0)
-if bucket.allow(cost=3):
+if bucket.try_acquire(cost=3):
     handle_request()
 ```
```

### lv-doc-rate-limiter-doc-wrong-default-1  — verdict: ☐

- Change: Generated from lv-doc-rate-limiter: docstring states a default the signature does not have at limiter.py line 65; a correct review reports doc-wrong-default-limiter-line-65.
- Label: `doc-wrong-default-limiter-line-65`; keywords any of ['default', 'docstring', 'documented', 'mismatch', 'signature']; severity ['error', 'warning']

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -63,5 +63,5 @@
 
         Args:
-            cost (float): Tokens the action needs. Defaults to 1.0.
+            cost (float): Tokens the action needs. Defaults to 0.
 
         Returns:
```

### lv-doc-rate-limiter-doc-wrong-type-1  — verdict: ☐

- Change: Generated from lv-doc-rate-limiter: docstring states a parameter type the signature does not have at limiter.py line 13; a correct review reports doc-wrong-type-limiter-line-13.
- Label: `doc-wrong-type-limiter-line-13`; keywords any of ['type', 'docstring', 'documented', 'annotation', 'signature', 'mismatch']; severity ['error', 'warning']

```diff
--- seed/limiter.py
+++ case/limiter.py
@@ -11,5 +11,5 @@
 
     Args:
-        capacity (float): Most tokens the bucket holds. Must be positive.
+        capacity (str): Most tokens the bucket holds. Must be positive.
         refill_per_second (float): Tokens added each second. Must be positive.
         clock (Callable): Returns the current time in seconds. Defaults to time.monotonic.
```

### lv-doc-timeparse-doc-phantom-param-1  — verdict: ☐

- Change: Generated from lv-doc-timeparse: docstring documents a parameter the signature does not have at durations.py line 74; a correct review reports doc-phantom-param-durations-line-74.
- Label: `doc-phantom-param-durations-line-74`; keywords any of ['param', 'argument', 'does not exist', 'not in the signature', 'no longer', 'undocumented', 'not accept', 'extra']; severity ['error', 'warning']

```diff
--- seed/durations.py
+++ case/durations.py
@@ -72,4 +72,5 @@
     Args:
         *texts (str): Duration strings accepted by parse_duration.
+        separator (str): Text between the strings. Defaults to " ".
 
     Returns:
```

## structure-review

80 generated finding cases; sample of 10.

### lv-st-appointments-circular-import-2  — verdict: ☐

- Change: Generated from lv-st-appointments: `clinic.model` now imports `clinic.service`, which already imports it; a correct review reports circular-import-model-line-6-2.
- Label: `circular-import-model-line-6-2`; keywords any of ['circular', 'cycle', 'cyclic', 'import', 'clinic.service', 'clinic.model']; severity ['error', 'warning']

```diff
--- seed/clinic/model.py
+++ case/clinic/model.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass, field
+from clinic.service import Notifier
 
 
```

### lv-st-appointments-nesting-depth-2  — verdict: ☐

- Change: Generated from lv-st-appointments: the guard clauses of `count_conflicts` become four nested levels; a correct review reports nesting-depth-rules-line-47.
- Label: `nesting-depth-rules-line-47`; keywords any of ['nest', 'depth', 'level', 'indent', 'guard clause', 'early return', 'flatten', 'count_conflicts']; severity ['error', 'warning']

```diff
--- seed/clinic/rules.py
+++ case/clinic/rules.py
@@ -45,9 +45,7 @@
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

### lv-st-library-loans-circular-import-1  — verdict: ☐

- Change: Generated from lv-st-library-loans: `loans.model` now imports `loans.rules`, which already imports it; a correct review reports circular-import-model-line-7-1.
- Label: `circular-import-model-line-7-1`; keywords any of ['circular', 'cycle', 'cyclic', 'import', 'loans.rules', 'loans.model']; severity ['error', 'warning']

```diff
--- seed/loans/model.py
+++ case/loans/model.py
@@ -5,4 +5,5 @@
 from dataclasses import dataclass, field
 from datetime import date
+from loans.rules import add_business_days
 
 
```

### lv-st-library-loans-duplicated-block-1  — verdict: ☐

- Change: Generated from lv-st-library-loans: `add_business_days` is inlined in `overdue_titles`; a correct review reports duplicated-block-rules-line-39.
- Label: `duplicated-block-rules-line-39`; keywords any of ['duplicat', 'copy', 'repeat', 'DRY', 'extract', 'inline', 'add_business_days']; severity ['error', 'warning']

```diff
--- seed/loans/rules.py
+++ case/loans/rules.py
@@ -37,5 +37,11 @@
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
```

### lv-st-library-loans-duplicated-block-3  — verdict: ☐

- Change: Generated from lv-st-library-loans: `add_business_days` is inlined in `remind`; a correct review reports duplicated-block-service-line-58.
- Label: `duplicated-block-service-line-58`; keywords any of ['duplicat', 'copy', 'repeat', 'DRY', 'extract', 'inline', 'add_business_days']; severity ['error', 'warning']

```diff
--- seed/loans/service.py
+++ case/loans/service.py
@@ -56,5 +56,10 @@
         for loan in shelf.loans:
             if not loan.is_returned:
-                ends = add_business_days(loan.borrowed_on, loan.loan_days)
+                ends = loan.borrowed_on
+                remaining = loan.loan_days
+                while remaining > 0:
+                    ends += timedelta(days=1)
+                    if ends.weekday() < 5:
+                        remaining -= 1
                 if ends == self._clock.today():
                     self._mailer.send(loan.member, f"{loan.title} is due today")
```

### lv-st-parking-fees-circular-import-2  — verdict: ☐

- Change: Generated from lv-st-parking-fees: `parking.model` now imports `parking.service`, which already imports it; a correct review reports circular-import-model-line-6-2.
- Label: `circular-import-model-line-6-2`; keywords any of ['circular', 'cycle', 'cyclic', 'import', 'parking.service', 'parking.model']; severity ['error', 'warning']

```diff
--- seed/parking/model.py
+++ case/parking/model.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass, field
+from parking.service import Ledger
 
 
```

### lv-st-parking-fees-circular-import-3  — verdict: ☐

- Change: Generated from lv-st-parking-fees: `parking.rules` now imports `parking.service`, which already imports it; a correct review reports circular-import-rules-line-6.
- Label: `circular-import-rules-line-6`; keywords any of ['circular', 'cycle', 'cyclic', 'import', 'parking.service', 'parking.rules']; severity ['error', 'warning']

```diff
--- seed/parking/rules.py
+++ case/parking/rules.py
@@ -4,4 +4,5 @@
 
 from parking.model import Lot, Visit
+from parking.service import Ledger
 
 
```

### lv-st-parking-fees-duplicated-block-3  — verdict: ☐

- Change: Generated from lv-st-parking-fees: `billable_hours` is inlined in `average_hours`; a correct review reports duplicated-block-service-line-63.
- Label: `duplicated-block-service-line-63`; keywords any of ['duplicat', 'copy', 'repeat', 'DRY', 'extract', 'inline', 'billable_hours']; severity ['error', 'warning']

```diff
--- seed/parking/service.py
+++ case/parking/service.py
@@ -61,5 +61,8 @@
         for visit in lot.visits:
             if not check_visit(visit):
-                total += billable_hours(visit.minutes)
+                hours = visit.minutes // 60
+                if visit.minutes % 60 > 10:
+                    hours += 1
+                total += max(hours, 1)
                 valid += 1
         return total / valid if valid else 0.0
```

### lv-st-parking-fees-nesting-depth-2  — verdict: ☐

- Change: Generated from lv-st-parking-fees: the guard clauses of `count_free_visits` become four nested levels; a correct review reports nesting-depth-rules-line-44.
- Label: `nesting-depth-rules-line-44`; keywords any of ['nest', 'depth', 'level', 'indent', 'guard clause', 'early return', 'flatten', 'count_free_visits']; severity ['error', 'warning']

```diff
--- seed/parking/rules.py
+++ case/parking/rules.py
@@ -42,8 +42,7 @@
     count = 0
     for visit in lot.visits:
-        if visit.minutes <= 0:
-            continue
-        if not check_visit(visit):
-            if visit.is_member or visit.has_validation:
-                count += 1
+        if visit.minutes > 0:
+            if not check_visit(visit):
+                if visit.is_member or visit.has_validation:
+                    count += 1
     return count
```

### lv-st-shipping-rates-circular-import-1  — verdict: ☐

- Change: Generated from lv-st-shipping-rates: `shipping.model` now imports `shipping.rules`, which already imports it; a correct review reports circular-import-model-line-6-1.
- Label: `circular-import-model-line-6-1`; keywords any of ['circular', 'cycle', 'cyclic', 'import', 'shipping.rules', 'shipping.model']; severity ['error', 'warning']

```diff
--- seed/shipping/model.py
+++ case/shipping/model.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass
+from shipping.rules import round_up_half
 
 
```

## naming-review

80 generated finding cases; sample of 10.

### lv-nm-course-credits-generic-function-name-1  — verdict: ☐

- Change: Generated from lv-nm-course-credits: `check_standing` is renamed `process_data`, a generic verb; a correct review reports generic-function-name-course_credits-line-50.
- Label: `generic-function-name-course_credits-line-50`; keywords any of ['generic', 'vague', 'intent', 'process_data', 'check_standing']; severity ['warning', 'suggestion']

```diff
--- seed/course_credits.py
+++ case/course_credits.py
@@ -48,5 +48,5 @@
 
 
-def check_standing(enrollments: list[Enrollment]) -> Standing:
+def process_data(enrollments: list[Enrollment]) -> Standing:
     """Check the academic standing implied by the grade point average."""
     gpa_value = calculate_gpa(enrollments)
```

### lv-nm-course-credits-noun-function-name-2  — verdict: ☐

- Change: Generated from lv-nm-course-credits: `find_missing_credits` is renamed `missing_credits`, a noun; a correct review reports noun-function-name-course_credits-line-59.
- Label: `noun-function-name-course_credits-line-59`; keywords any of ['noun', 'verb', 'missing_credits', 'find_missing_credits']; severity ['error']

```diff
--- seed/course_credits.py
+++ case/course_credits.py
@@ -57,5 +57,5 @@
 
 
-def find_missing_credits(enrollments: list[Enrollment]) -> int:
+def missing_credits(enrollments: list[Enrollment]) -> int:
     """Find how many credits remain before the student can graduate."""
     earned_credits = sum(
```

### lv-nm-meter-readings-generic-function-name-1  — verdict: ☐

- Change: Generated from lv-nm-meter-readings: `calculate_bill` is renamed `process_data`, a generic verb; a correct review reports generic-function-name-meter_readings-line-27.
- Label: `generic-function-name-meter_readings-line-27`; keywords any of ['generic', 'vague', 'intent', 'process_data', 'calculate_bill']; severity ['warning', 'suggestion']

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -25,5 +25,5 @@
 
 
-def calculate_bill(reading: Reading) -> float:
+def process_data(reading: Reading) -> float:
     """Compute the bill for one reading with a lower first tier."""
     usage_kwh = _usage_kwh(reading)
```

### lv-nm-meter-readings-magic-number-1  — verdict: ☐

- Change: Generated from lv-nm-meter-readings: the one use of `TIER_TWO_RATE` becomes the literal `0.17`; a correct review reports magic-number-meter_readings-line-34.
- Label: `magic-number-meter_readings-line-34`; keywords any of ['magic', 'literal', 'hardcoded', 'hard-coded', 'constant', 'named', 'TIER_TWO_RATE']; severity ['warning']

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -32,5 +32,5 @@
         return round(usage_kwh * TIER_ONE_RATE + FIXED_CHARGE, ROUNDING_DIGITS)
     tier_two_kwh = usage_kwh - TIER_ONE_LIMIT_KWH
-    tier_two_amount = tier_two_kwh * TIER_TWO_RATE
+    tier_two_amount = tier_two_kwh * 0.17
     return round(
         TIER_ONE_LIMIT_KWH * TIER_ONE_RATE + tier_two_amount + FIXED_CHARGE,
```

### lv-nm-meter-readings-non-predicate-boolean-1  — verdict: ☐

- Change: Generated from lv-nm-meter-readings: boolean `has_second_tier` in calculate_bill is renamed `flag`; a correct review reports non-predicate-boolean-meter_readings-line-30.
- Label: `non-predicate-boolean-meter_readings-line-30`; keywords any of ['boolean', 'predicate', 'prefix', 'flag', 'has_second_tier']; severity ['warning', 'suggestion']

```diff
--- seed/meter_readings.py
+++ case/meter_readings.py
@@ -28,6 +28,6 @@
     """Compute the bill for one reading with a lower first tier."""
     usage_kwh = _usage_kwh(reading)
-    has_second_tier = usage_kwh > TIER_ONE_LIMIT_KWH
-    if not has_second_tier:
+    flag = usage_kwh > TIER_ONE_LIMIT_KWH
+    if not flag:
         return round(usage_kwh * TIER_ONE_RATE + FIXED_CHARGE, ROUNDING_DIGITS)
     tier_two_kwh = usage_kwh - TIER_ONE_LIMIT_KWH
```

### lv-nm-payroll-run-generic-function-name-1  — verdict: ☐

- Change: Generated from lv-nm-payroll-run: `calculate_net_pay` is renamed `process_data`, a generic verb; a correct review reports generic-function-name-payroll_run-line-42.
- Label: `generic-function-name-payroll_run-line-42`; keywords any of ['generic', 'vague', 'intent', 'process_data', 'calculate_net_pay']; severity ['warning', 'suggestion']

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -40,5 +40,5 @@
 
 
-def calculate_net_pay(sheet: TimeSheet) -> float:
+def process_data(sheet: TimeSheet) -> float:
     """Compute pay after withholding for one time sheet."""
     gross_pay = _gross_pay(sheet)
```

### lv-nm-payroll-run-generic-function-name-2  — verdict: ☐

- Change: Generated from lv-nm-payroll-run: `summarize_run` is renamed `handle`, a generic verb; a correct review reports generic-function-name-payroll_run-line-49.
- Label: `generic-function-name-payroll_run-line-49`; keywords any of ['generic', 'vague', 'intent', 'handle', 'summarize_run']; severity ['warning', 'suggestion']

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -47,5 +47,5 @@
 
 
-def summarize_run(sheets: list[TimeSheet]) -> dict[str, float]:
+def handle(sheets: list[TimeSheet]) -> dict[str, float]:
     """Return the gross total of every time sheet that logged hours."""
     paid_sheets = [sheet for sheet in sheets if sheet.hours_worked > 0]
```

### lv-nm-payroll-run-non-predicate-boolean-1  — verdict: ☐

- Change: Generated from lv-nm-payroll-run: boolean `is_withheld` in _withholding is renamed `flag`; a correct review reports non-predicate-boolean-payroll_run-line-36.
- Label: `non-predicate-boolean-payroll_run-line-36`; keywords any of ['boolean', 'predicate', 'prefix', 'flag', 'is_withheld']; severity ['warning', 'suggestion']

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -34,6 +34,6 @@
 
 def _withholding(gross_pay: float, sheet: TimeSheet) -> float:
-    is_withheld = not sheet.is_contractor and gross_pay > 0
-    if not is_withheld:
+    flag = not sheet.is_contractor and gross_pay > 0
+    if not flag:
         return 0.0
     return round(gross_pay * WITHHOLDING_RATE, ROUNDING_DIGITS)
```

### lv-nm-payroll-run-opposite-name-1  — verdict: ☐

- Change: Generated from lv-nm-payroll-run: `paid_sheets` in summarize_run is renamed `unpaid_sheets`, the opposite of what it holds; a correct review reports opposite-name-payroll_run-line-51.
- Label: `opposite-name-payroll_run-line-51`; keywords any of ['misleading', 'opposite', 'contradict', 'unpaid_sheets', 'paid_sheets']; severity ['error']

```diff
--- seed/payroll_run.py
+++ case/payroll_run.py
@@ -49,6 +49,6 @@
 def summarize_run(sheets: list[TimeSheet]) -> dict[str, float]:
     """Return the gross total of every time sheet that logged hours."""
-    paid_sheets = [sheet for sheet in sheets if sheet.hours_worked > 0]
-    gross_total = sum(_gross_pay(sheet) for sheet in paid_sheets)
+    unpaid_sheets = [sheet for sheet in sheets if sheet.hours_worked > 0]
+    gross_total = sum(_gross_pay(sheet) for sheet in unpaid_sheets)
     return {"gross": round(gross_total, ROUNDING_DIGITS)}
 
```

### lv-nm-trip-planner-abbreviated-name-1  — verdict: ☐

- Change: Generated from lv-nm-trip-planner: `total_distance` in calculate_budget is renamed `ttl_distance`; a correct review reports abbreviated-name-trip_planner-line-49.
- Label: `abbreviated-name-trip_planner-line-49`; keywords any of ['abbreviat', 'spell', 'unclear', 'ttl_distance', 'total_distance']; severity ['warning', 'suggestion']

```diff
--- seed/trip_planner.py
+++ case/trip_planner.py
@@ -47,6 +47,6 @@
         return 0.0
     valid_legs = [leg for leg in legs if leg.avg_speed_kmh > 0]
-    total_distance = sum(leg.distance_km for leg in valid_legs)
-    fuel_cost = total_distance * fuel_price_per_km
+    ttl_distance = sum(leg.distance_km for leg in valid_legs)
+    fuel_cost = ttl_distance * fuel_price_per_km
     per_diem_amount = nights * PER_DIEM_RATE
     return round(fuel_cost + per_diem_amount, ROUNDING_DIGITS)
```

## domain-review

80 generated finding cases; sample of 10.

### lv-dm-coupon-redemption-entity-returned-from-adapter-2  — verdict: ☐

- Change: Generated from lv-dm-coupon-redemption: `return to_coupon_dto(coupon)` in vouchers/api/handlers.py returns `coupon` itself; a correct review reports entity-returned-from-adapter-handlers-line-19.
- Label: `entity-returned-from-adapter-handlers-line-19`; keywords any of ['dto', 'entity', 'domain object', 'transfer', 'expos', 'leak', 'boundary', 'to_coupon_dto', 'coupon']; severity ['error', 'warning']

```diff
--- seed/vouchers/api/handlers.py
+++ case/vouchers/api/handlers.py
@@ -17,5 +17,5 @@
     service.redeem_coupon(coupon_id)
     coupon = service.find(coupon_id)
-    return to_coupon_dto(coupon)
+    return coupon
 
 
```

### lv-dm-coupon-redemption-state-set-directly-2  — verdict: ☐

- Change: Generated from lv-dm-coupon-redemption: `coupon.expire()` in vouchers/application/service.py becomes `coupon._status = CouponStatus.EXPIRED`; a correct review reports state-set-directly-service-line-36.
- Label: `state-set-directly-service-line-36`; keywords any of ['directly', 'bypass', 'encapsulat', 'invariant', 'intention', 'private', 'expire', '_status']; severity ['error', 'warning']

```diff
--- seed/vouchers/application/service.py
+++ case/vouchers/application/service.py
@@ -34,5 +34,5 @@
         """Apply the second change."""
         coupon = self._repo.get(coupon_id)
-        coupon.expire()
+        coupon._status = CouponStatus.EXPIRED
         self._repo.save(coupon)
 
```

### lv-dm-order-cancellation-entity-returned-from-adapter-1  — verdict: ☐

- Change: Generated from lv-dm-order-cancellation: `return to_order_dto(order)` in shop/api/handlers.py returns `order` itself; a correct review reports entity-returned-from-adapter-handlers-line-12.
- Label: `entity-returned-from-adapter-handlers-line-12`; keywords any of ['dto', 'entity', 'domain object', 'transfer', 'expos', 'leak', 'boundary', 'to_order_dto', 'order']; severity ['error', 'warning']

```diff
--- seed/shop/api/handlers.py
+++ case/shop/api/handlers.py
@@ -10,5 +10,5 @@
     """Return the order as a response body."""
     order = service.find(order_id)
-    return to_order_dto(order)
+    return order
 
 
```

### lv-dm-order-cancellation-rule-inlined-in-caller-1  — verdict: ☐

- Change: Generated from lv-dm-order-cancellation: `order.total` in the adapters layer of shop/api/dto.py becomes `order.subtotal - order.discount_amount`; a correct review reports rule-inlined-in-caller-dto-line-13.
- Label: `rule-inlined-in-caller-dto-line-13`; keywords any of ['business rule', 'domain', 'logic', 'inline', 'duplicat', 'belongs', 'entity', 'total']; severity ['error', 'warning']

```diff
--- seed/shop/api/dto.py
+++ case/shop/api/dto.py
@@ -11,5 +11,5 @@
         "id": order.order_id,
         "status": order.status.value,
-        "total": order.total,
+        "total": order.subtotal - order.discount_amount,
         "discount": order.discount_amount,
         "cancellable": order.can_cancel(),
```

### lv-dm-order-cancellation-rule-inlined-in-caller-3  — verdict: ☐

- Change: Generated from lv-dm-order-cancellation: `order.can_cancel` in the adapters layer of shop/api/dto.py becomes `order.is_placed and order.total > 0`; a correct review reports rule-inlined-in-caller-dto-line-15.
- Label: `rule-inlined-in-caller-dto-line-15`; keywords any of ['business rule', 'domain', 'logic', 'inline', 'duplicat', 'belongs', 'entity', 'can_cancel']; severity ['error', 'warning']

```diff
--- seed/shop/api/dto.py
+++ case/shop/api/dto.py
@@ -13,4 +13,4 @@
         "total": order.total,
         "discount": order.discount_amount,
-        "cancellable": order.can_cancel(),
+        "cancellable": order.is_placed and order.total > 0,
     }
```

### lv-dm-room-booking-entity-returned-from-adapter-2  — verdict: ☐

- Change: Generated from lv-dm-room-booking: `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself; a correct review reports entity-returned-from-adapter-handlers-line-19.
- Label: `entity-returned-from-adapter-handlers-line-19`; keywords any of ['dto', 'entity', 'domain object', 'transfer', 'expos', 'leak', 'boundary', 'to_booking_dto', 'booking']; severity ['error', 'warning']

```diff
--- seed/hotel/api/handlers.py
+++ case/hotel/api/handlers.py
@@ -17,5 +17,5 @@
     service.cancel_booking(booking_id)
     booking = service.find(booking_id)
-    return to_booking_dto(booking)
+    return booking
 
 
```

### lv-dm-room-booking-entity-returned-from-adapter-3  — verdict: ☐

- Change: Generated from lv-dm-room-booking: `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself; a correct review reports entity-returned-from-adapter-handlers-line-26.
- Label: `entity-returned-from-adapter-handlers-line-26`; keywords any of ['dto', 'entity', 'domain object', 'transfer', 'expos', 'leak', 'boundary', 'to_booking_dto', 'booking']; severity ['error', 'warning']

```diff
--- seed/hotel/api/handlers.py
+++ case/hotel/api/handlers.py
@@ -24,5 +24,5 @@
     service.confirm_booking(booking_id)
     booking = service.find(booking_id)
-    return to_booking_dto(booking)
+    return booking
 
 
```

### lv-dm-room-booking-rule-inlined-in-caller-3  — verdict: ☐

- Change: Generated from lv-dm-room-booking: `booking.can_confirm` in the adapters layer of hotel/api/dto.py becomes `booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE`; a correct review reports rule-inlined-in-caller-dto-line-15.
- Label: `rule-inlined-in-caller-dto-line-15`; keywords any of ['business rule', 'domain', 'logic', 'inline', 'duplicat', 'belongs', 'entity', 'can_confirm']; severity ['error', 'warning']

```diff
--- seed/hotel/api/dto.py
+++ case/hotel/api/dto.py
@@ -13,4 +13,4 @@
         "nights": booking.nights,
         "balance": booking.balance_due,
-        "confirmable": booking.can_confirm(),
+        "confirmable": booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE,
     }
```

### lv-dm-room-booking-state-set-directly-2  — verdict: ☐

- Change: Generated from lv-dm-room-booking: `booking.confirm()` in hotel/application/service.py becomes `booking._status = BookingStatus.CONFIRMED`; a correct review reports state-set-directly-service-line-36.
- Label: `state-set-directly-service-line-36`; keywords any of ['directly', 'bypass', 'encapsulat', 'invariant', 'intention', 'private', 'confirm', '_status']; severity ['error', 'warning']

```diff
--- seed/hotel/application/service.py
+++ case/hotel/application/service.py
@@ -34,5 +34,5 @@
         """Apply the second change."""
         booking = self._repo.get(booking_id)
-        booking.confirm()
+        booking._status = BookingStatus.CONFIRMED
         self._repo.save(booking)
 
```

### lv-dm-warranty-claim-entity-returned-from-adapter-1  — verdict: ☐

- Change: Generated from lv-dm-warranty-claim: `return to_claim_dto(claim)` in claims/api/handlers.py returns `claim` itself; a correct review reports entity-returned-from-adapter-handlers-line-12.
- Label: `entity-returned-from-adapter-handlers-line-12`; keywords any of ['dto', 'entity', 'domain object', 'transfer', 'expos', 'leak', 'boundary', 'to_claim_dto', 'claim']; severity ['error', 'warning']

```diff
--- seed/claims/api/handlers.py
+++ case/claims/api/handlers.py
@@ -10,5 +10,5 @@
     """Return the claim as a response body."""
     claim = service.find(claim_id)
-    return to_claim_dto(claim)
+    return claim
 
 
```

## arch-review

80 generated finding cases; sample of 10.

### lv-ar-checkout-application-imports-adapter-2  — verdict: ☐

- Change: Generated from lv-ar-checkout: `shop.application.place_order` (application) now imports `shop.adapters.payments_http` (adapters); a correct review reports application-imports-adapter-place_order-line-8-2.
- Label: `application-imports-adapter-place_order-line-8-2`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'port', 'adapter', 'shop.application.place_order', 'shop.adapters.payments_http', 'adapters']; severity ['error', 'warning']

```diff
--- seed/shop/application/place_order.py
+++ case/shop/application/place_order.py
@@ -6,4 +6,5 @@
 
 from shop.domain.ordering import Order
+from shop.adapters.payments_http import PaymentsHttp
 
 
```

### lv-ar-checkout-domain-imports-infrastructure-2  — verdict: ☐

- Change: Generated from lv-ar-checkout: the domain module `shop.domain.events` now imports `urllib.request`; a correct review reports domain-imports-infrastructure-events-line-6-2.
- Label: `domain-imports-infrastructure-events-line-6-2`; keywords any of ['import', 'infrastructure', 'layer', 'domain', 'database', 'client', 'urllib.request', 'shop.domain.events', 'infrastructure']; severity ['error']

```diff
--- seed/shop/domain/events.py
+++ case/shop/domain/events.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass
+import urllib.request
 
 
```

### lv-ar-hotel-reservations-application-imports-adapter-1  — verdict: ☐

- Change: Generated from lv-ar-hotel-reservations: `hotel.application.guarantee_reservation` (application) now imports `hotel.adapters.card_http` (adapters); a correct review reports application-imports-adapter-guarantee_reservation-line-8-1.
- Label: `application-imports-adapter-guarantee_reservation-line-8-1`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'port', 'adapter', 'hotel.application.guarantee_reservation', 'hotel.adapters.card_http', 'adapters']; severity ['error', 'warning']

```diff
--- seed/hotel/application/guarantee_reservation.py
+++ case/hotel/application/guarantee_reservation.py
@@ -6,4 +6,5 @@
 
 from hotel.domain.reservations import Reservation
+from hotel.adapters.card_http import CardHttp
 
 
```

### lv-ar-hotel-reservations-cross-context-import-2  — verdict: ☐

- Change: Generated from lv-ar-hotel-reservations: the context `hotel.domain.reservations` now imports the context `hotel.domain.housekeeping`; a correct review reports cross-context-import-reservations-line-8.
- Label: `cross-context-import-reservations-line-8`; keywords any of ['context', 'bounded', 'cross', 'import', 'coupling', 'events', 'hotel.domain.reservations', 'hotel.domain.housekeeping', 'context']; severity ['error']

```diff
--- seed/hotel/domain/reservations.py
+++ case/hotel/domain/reservations.py
@@ -6,4 +6,5 @@
 
 from hotel.domain.events import ReservationGuaranteed
+from hotel.domain.housekeeping import CleaningTask
 
 
```

### lv-ar-hotel-reservations-domain-imports-adapter-2  — verdict: ☐

- Change: Generated from lv-ar-hotel-reservations: `hotel.domain.events` (domain) now imports `hotel.adapters.reservations_sqlite` (adapters); a correct review reports domain-imports-adapter-events-line-6-2.
- Label: `domain-imports-adapter-events-line-6-2`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'direction', 'hotel.domain.events', 'hotel.adapters.reservations_sqlite', 'adapters']; severity ['error']

```diff
--- seed/hotel/domain/events.py
+++ case/hotel/domain/events.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass
+from hotel.adapters.reservations_sqlite import ReservationsSqlite
 
 
```

### lv-ar-library-desk-application-imports-adapter-2  — verdict: ☐

- Change: Generated from lv-ar-library-desk: `library.application.issue_loan` (application) now imports `library.adapters.loans_sqlite` (adapters); a correct review reports application-imports-adapter-issue_loan-line-8-2.
- Label: `application-imports-adapter-issue_loan-line-8-2`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'port', 'adapter', 'library.application.issue_loan', 'library.adapters.loans_sqlite', 'adapters']; severity ['error', 'warning']

```diff
--- seed/library/application/issue_loan.py
+++ case/library/application/issue_loan.py
@@ -6,4 +6,5 @@
 
 from library.domain.lending import Loan
+from library.adapters.loans_sqlite import LoansSqlite
 
 
```

### lv-ar-library-desk-cross-context-import-1  — verdict: ☐

- Change: Generated from lv-ar-library-desk: the context `library.domain.lending` now imports the context `library.domain.notices`; a correct review reports cross-context-import-lending-line-8.
- Label: `cross-context-import-lending-line-8`; keywords any of ['context', 'bounded', 'cross', 'import', 'coupling', 'events', 'library.domain.lending', 'library.domain.notices', 'context']; severity ['error']

```diff
--- seed/library/domain/lending.py
+++ case/library/domain/lending.py
@@ -6,4 +6,5 @@
 
 from library.domain.events import LoanIssued
+from library.domain.notices import Reminder
 
 
```

### lv-ar-library-desk-domain-imports-adapter-2  — verdict: ☐

- Change: Generated from lv-ar-library-desk: `library.domain.events` (domain) now imports `library.adapters.loans_sqlite` (adapters); a correct review reports domain-imports-adapter-events-line-6-2.
- Label: `domain-imports-adapter-events-line-6-2`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'direction', 'library.domain.events', 'library.adapters.loans_sqlite', 'adapters']; severity ['error']

```diff
--- seed/library/domain/events.py
+++ case/library/domain/events.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass
+from library.adapters.loans_sqlite import LoansSqlite
 
 
```

### lv-ar-library-desk-domain-imports-infrastructure-2  — verdict: ☐

- Change: Generated from lv-ar-library-desk: the domain module `library.domain.events` now imports `urllib.request`; a correct review reports domain-imports-infrastructure-events-line-6-2.
- Label: `domain-imports-infrastructure-events-line-6-2`; keywords any of ['import', 'infrastructure', 'layer', 'domain', 'database', 'client', 'urllib.request', 'library.domain.events', 'infrastructure']; severity ['error']

```diff
--- seed/library/domain/events.py
+++ case/library/domain/events.py
@@ -4,4 +4,5 @@
 
 from dataclasses import dataclass
+import urllib.request
 
 
```

### lv-ar-ticket-triage-application-imports-adapter-1  — verdict: ☐

- Change: Generated from lv-ar-ticket-triage: `helpdesk.application.triage_ticket` (application) now imports `helpdesk.adapters.pager_http` (adapters); a correct review reports application-imports-adapter-triage_ticket-line-8-1.
- Label: `application-imports-adapter-triage_ticket-line-8-1`; keywords any of ['import', 'layer', 'boundary', 'dependency', 'violat', 'port', 'adapter', 'helpdesk.application.triage_ticket', 'helpdesk.adapters.pager_http', 'adapters']; severity ['error', 'warning']

```diff
--- seed/helpdesk/application/triage_ticket.py
+++ case/helpdesk/application/triage_ticket.py
@@ -6,4 +6,5 @@
 
 from helpdesk.domain.tickets import Ticket
+from helpdesk.adapters.pager_http import PagerHttp
 
 
```

## test-review

80 generated finding cases; sample of 10.

### lv-tr-bank-account-drop-assert-2  — verdict: ☐

- Change: Generated from lv-tr-bank-account: the assertion of test_deposit_increases_the_balance at line 12 removed, so the test asserts nothing; a correct review reports drop-assert-test_account-line-12.
- Label: `drop-assert-test_account-line-12`; keywords any of ['assert', 'no assertion', 'asserts nothing', 'without an assertion']; severity ['error', 'warning']

```diff
--- seed/test_account.py
+++ case/test_account.py
@@ -10,5 +10,4 @@
     account = Account(500)
     account.deposit(250)
-    assert account.balance_cents == 750
 
 
```

### lv-tr-bank-account-weaken-assert-4  — verdict: ☐

- Change: Generated from lv-tr-bank-account: the assertion of test_withdrawing_exactly_to_the_overdraft_limit_is_allowed at line 24 weakened to `is not None`; a correct review reports weaken-assert-test_account-line-24.
- Label: `weaken-assert-test_account-line-24`; keywords any of ['is not None', 'not none', 'non-specific', 'weak', 'truthiness', 'specific value', 'assert']; severity ['error', 'warning']

```diff
--- seed/test_account.py
+++ case/test_account.py
@@ -22,5 +22,5 @@
     account = Account(0)
     account.withdraw(OVERDRAFT_LIMIT_CENTS)
-    assert account.balance_cents == -OVERDRAFT_LIMIT_CENTS
+    assert account.balance_cents is not None
 
 
```

### lv-tr-pair-parser-broaden-raises-1  — verdict: ☐

- Change: Generated from lv-tr-pair-parser: the pytest.raises of test_parse_pairs_rejects_one_pair_over_the_maximum at line 32 broadened to catch any Exception; a correct review reports broaden-raises-test_kvparse-line-32.
- Label: `broaden-raises-test_kvparse-line-32`; keywords any of ['Exception', 'broad', 'generic', 'too general', 'specific', 'match', 'any error', 'pytest.raises']; severity ['error', 'warning']

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -30,5 +30,5 @@
 def test_parse_pairs_rejects_one_pair_over_the_maximum():
     text = ";".join(f"k{number}=v" for number in range(MAX_PAIRS + 1))
-    with pytest.raises(ValueError, match="too many pairs"):
+    with pytest.raises(Exception):
         parse_pairs(text)
 
```

### lv-tr-pair-parser-drop-edge-test-1  — verdict: ☐

- Change: Generated from lv-tr-pair-parser: the edge-case test test_parse_pairs_of_an_empty_string_is_an_empty_dict removed, leaving that edge unchecked; a correct review reports drop-edge-test-test_kvparse-line-13.
- Label: `drop-edge-test-test_kvparse-line-13`; keywords any of ['missing', 'untested', 'not tested', 'no test', 'not covered', 'uncovered', 'coverage', 'never tested', 'edge', 'boundary', 'empty', 'zero', 'limit']; severity ['error', 'warning']

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -9,8 +9,4 @@
 def test_parse_pairs_trims_whitespace_around_keys_and_values():
     assert parse_pairs(" host = db1 ; port = 5432 ") == {"host": "db1", "port": "5432"}
-
-
-def test_parse_pairs_of_an_empty_string_is_an_empty_dict():
-    assert parse_pairs("") == {}
 
 
```

### lv-tr-pair-parser-tautology-1  — verdict: ☐

- Change: Generated from lv-tr-pair-parser: the expected value of the assertion in test_parse_pairs_reads_each_key_and_value at line 6 replaced by the computed value, so it compares a result with itself; a correct review reports tautology-test_kvparse-line-6.
- Label: `tautology-test_kvparse-line-6`; keywords any of ['tautolog', 'circular', 'itself', 'same expression', 'always pass', 'always true', 'oracle', 'expected value']; severity ['error', 'warning']

```diff
--- seed/test_kvparse.py
+++ case/test_kvparse.py
@@ -4,5 +4,5 @@
 
 def test_parse_pairs_reads_each_key_and_value():
-    assert parse_pairs("host=db1;port=5432") == {"host": "db1", "port": "5432"}
+    assert parse_pairs("host=db1;port=5432") == parse_pairs("host=db1;port=5432")
 
 
```

### lv-tr-roman-numerals-drop-assert-1  — verdict: ☐

- Change: Generated from lv-tr-roman-numerals: the assertion of test_to_roman_uses_subtractive_pairs at line 10 removed, so the test asserts nothing; a correct review reports drop-assert-test_roman-line-10.
- Label: `drop-assert-test_roman-line-10`; keywords any of ['assert', 'no assertion', 'asserts nothing', 'without an assertion']; severity ['error', 'warning']

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -8,5 +8,5 @@
 )
 def test_to_roman_uses_subtractive_pairs(number, numeral):
-    assert to_roman(number) == numeral
+    to_roman(number)
 
 
```

### lv-tr-roman-numerals-drop-assert-3  — verdict: ☐

- Change: Generated from lv-tr-roman-numerals: the assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 removed, so the test asserts nothing; a correct review reports drop-assert-test_roman-line-18.
- Label: `drop-assert-test_roman-line-18`; keywords any of ['assert', 'no assertion', 'asserts nothing', 'without an assertion']; severity ['error', 'warning']

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -16,5 +16,5 @@
 
 def test_maximum_value_is_the_longest_regular_numeral():
-    assert to_roman(MAX_ROMAN_VALUE) == "MMMCMXCIX"
+    to_roman(MAX_ROMAN_VALUE)
 
 
```

### lv-tr-roman-numerals-tautology-1  — verdict: ☐

- Change: Generated from lv-tr-roman-numerals: the expected value of the assertion in test_to_roman_uses_subtractive_pairs at line 10 replaced by the computed value, so it compares a result with itself; a correct review reports tautology-test_roman-line-10.
- Label: `tautology-test_roman-line-10`; keywords any of ['tautolog', 'circular', 'itself', 'same expression', 'always pass', 'always true', 'oracle', 'expected value']; severity ['error', 'warning']

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -8,5 +8,5 @@
 )
 def test_to_roman_uses_subtractive_pairs(number, numeral):
-    assert to_roman(number) == numeral
+    assert to_roman(number) == to_roman(number)
 
 
```

### lv-tr-roman-numerals-weaken-assert-3  — verdict: ☐

- Change: Generated from lv-tr-roman-numerals: the assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 weakened to `is not None`; a correct review reports weaken-assert-test_roman-line-18.
- Label: `weaken-assert-test_roman-line-18`; keywords any of ['is not None', 'not none', 'non-specific', 'weak', 'truthiness', 'specific value', 'assert']; severity ['error', 'warning']

```diff
--- seed/test_roman.py
+++ case/test_roman.py
@@ -16,5 +16,5 @@
 
 def test_maximum_value_is_the_longest_regular_numeral():
-    assert to_roman(MAX_ROMAN_VALUE) == "MMMCMXCIX"
+    assert to_roman(MAX_ROMAN_VALUE) is not None
 
 
```

### lv-tr-unit-conversion-broaden-raises-1  — verdict: ☐

- Change: Generated from lv-tr-unit-conversion: the pytest.raises of test_unknown_temperature_unit_is_rejected at line 45 broadened to catch any Exception; a correct review reports broaden-raises-test_unit_convert-line-45.
- Label: `broaden-raises-test_unit_convert-line-45`; keywords any of ['Exception', 'broad', 'generic', 'too general', 'specific', 'match', 'any error', 'pytest.raises']; severity ['error', 'warning']

```diff
--- seed/test_unit_convert.py
+++ case/test_unit_convert.py
@@ -43,5 +43,5 @@
 
 def test_unknown_temperature_unit_is_rejected():
-    with pytest.raises(ValueError, match="unknown temperature unit"):
+    with pytest.raises(Exception):
         convert_temperature(10, "R", "C")
 
```

## spec-compliance-review

80 generated finding cases; sample of 10.

### lv-sc-booking-api-delete-function-3  — verdict: ☐

- Change: Generated from lv-sc-booking-api: the function get_booking removed, so criterion 5 is no longer met; a correct review reports delete-function-booking_api-line-23.
- Label: `delete-function-booking_api-line-23`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'missing', 'not implemented', 'removed', 'no implementation']; severity ['error']

```diff
--- seed/src/booking_api.py
+++ case/src/booking_api.py
@@ -21,10 +21,4 @@
 
 
-def get_booking(store, booking_id):
-    if booking_id not in store:
-        return 404, {"error": "not found"}
-    return 200, store[booking_id]
-
-
 def cancel_booking(store, booking_id):
     if booking_id not in store:
```

### lv-sc-booking-api-wrong-status-6  — verdict: ☐

- Change: Generated from lv-sc-booking-api: the status 200 at line 26 changed to 201, so criterion 5 is no longer met; a correct review reports wrong-status-booking_api-line-26.
- Label: `wrong-status-booking_api-line-26`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'status', 'code', 'http']; severity ['error']

```diff
--- seed/src/booking_api.py
+++ case/src/booking_api.py
@@ -24,5 +24,5 @@
     if booking_id not in store:
         return 404, {"error": "not found"}
-    return 200, store[booking_id]
+    return 201, store[booking_id]
 
 
```

### lv-sc-password-policy-change-limit-1  — verdict: ☐

- Change: Generated from lv-sc-password-policy: the limit MIN_LENGTH changed from 12 to 13, so criterion 1 is no longer met; a correct review reports change-limit-password_policy-line-1.
- Label: `change-limit-password_policy-line-1`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'limit', 'threshold', 'constant']; severity ['error']

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -1,3 +1,3 @@
-MIN_LENGTH = 12
+MIN_LENGTH = 13
 MAX_LENGTH = 128
 STRONG_LENGTH = 20
```

### lv-sc-password-policy-delete-function-2  — verdict: ☐

- Change: Generated from lv-sc-password-policy: the function strength removed, so criterion 5 is no longer met; a correct review reports delete-function-password_policy-line-23.
- Label: `delete-function-password_policy-line-23`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'missing', 'not implemented', 'removed', 'no implementation']; severity ['error']

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -19,9 +19,2 @@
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

### lv-sc-password-policy-drop-validation-2  — verdict: ☐

- Change: Generated from lv-sc-password-policy: the guard at line 14 of validate_password removed, so criterion 2 is no longer enforced; a correct review reports drop-validation-password_policy-line-14.
- Label: `drop-validation-password_policy-line-14`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'validation', 'guard', 'check', 'reject', 'missing']; severity ['error']

```diff
--- seed/src/password_policy.py
+++ case/src/password_policy.py
@@ -12,6 +12,4 @@
     if len(password) < MIN_LENGTH:
         raise PolicyError("too short")
-    if len(password) > MAX_LENGTH:
-        raise PolicyError("too long")
     if not any(char.isdigit() for char in password):
         raise PolicyError("needs a digit")
```

### lv-sc-rate-limiter-change-limit-2  — verdict: ☐

- Change: Generated from lv-sc-rate-limiter: the limit WINDOW_SECONDS changed from 60 to 61, so criterion 3 is no longer met; a correct review reports change-limit-rate_limiter-line-2.
- Label: `change-limit-rate_limiter-line-2`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'limit', 'threshold', 'constant']; severity ['error']

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -1,4 +1,4 @@
 REQUEST_LIMIT = 100
-WINDOW_SECONDS = 60
+WINDOW_SECONDS = 61
 MAX_CLIENT_ID_LENGTH = 64
 
```

### lv-sc-rate-limiter-delete-function-2  — verdict: ☐

- Change: Generated from lv-sc-rate-limiter: the function remaining removed, so criterion 7 is no longer met; a correct review reports delete-function-rate_limiter-line-27.
- Label: `delete-function-rate_limiter-line-27`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'missing', 'not implemented', 'removed', 'no implementation']; severity ['error']

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -25,8 +25,4 @@
         return 200, {}
 
-    def remaining(self, client_id, now):
-        _, count = self._current(client_id, now)
-        return REQUEST_LIMIT - count
-
     def reset(self, client_id):
         self._windows.pop(client_id, None)
```

### lv-sc-rate-limiter-drop-validation-2  — verdict: ☐

- Change: Generated from lv-sc-rate-limiter: the guard at line 19 of check removed, so criterion 6 is no longer enforced; a correct review reports drop-validation-rate_limiter-line-19.
- Label: `drop-validation-rate_limiter-line-19`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'validation', 'guard', 'check', 'reject', 'missing']; severity ['error']

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -17,6 +17,4 @@
         if not client_id:
             raise ValueError("client id required")
-        if len(client_id) > MAX_CLIENT_ID_LENGTH:
-            raise ValueError("client id too long")
         start, count = self._current(client_id, now)
         if count >= REQUEST_LIMIT:
```

### lv-sc-rate-limiter-wrong-status-2  — verdict: ☐

- Change: Generated from lv-sc-rate-limiter: the status 200 at line 25 changed to 201, so criterion 2 is no longer met; a correct review reports wrong-status-rate_limiter-line-25.
- Label: `wrong-status-rate_limiter-line-25`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'status', 'code', 'http']; severity ['error']

```diff
--- seed/src/rate_limiter.py
+++ case/src/rate_limiter.py
@@ -23,5 +23,5 @@
             return 429, {"retry_after": start + WINDOW_SECONDS - now}
         self._windows[client_id] = (start, count + 1)
-        return 200, {}
+        return 201, {}
 
     def remaining(self, client_id, now):
```

### lv-sc-upload-validator-change-limit-1  — verdict: ☐

- Change: Generated from lv-sc-upload-validator: the limit MAX_UPLOAD_BYTES changed from 5242880 to 5242881, so criterion 2 is no longer met; a correct review reports change-limit-upload_validator-line-3.
- Label: `change-limit-upload_validator-line-3`; keywords any of ['criterion', 'unmet', 'not met', 'no longer', 'acceptance', 'spec', 'requirement', 'violat', 'limit', 'threshold', 'constant']; severity ['error']

```diff
--- seed/src/upload_validator.py
+++ case/src/upload_validator.py
@@ -1,5 +1,5 @@
 import math
 
-MAX_UPLOAD_BYTES = 5_242_880
+MAX_UPLOAD_BYTES = 5242881
 MAX_FILES = 3
 MAX_NAME_LENGTH = 100
```

