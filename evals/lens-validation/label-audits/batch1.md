# Batch-1 label check

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet.

## How to mark a case

1. Read **Problem**, then the diff. Red is the original line and green is the changed line.
2. Ask: **if I saw only the changed version, would I want a reviewer to flag this?** The reviewer sees the whole changed version, including any spec, tests and other files in the case folder. It never sees the original or the diff. Open the file link if the diff does not show enough.
3. Claude put a suggested mark in every heading. Change each one you disagree with:
   - ✅ Yes, it is a real problem, even a small one.
   - ❌ No, it is harmless, or nobody could tell from the file that it is wrong. Add a few words on why.
   - ❓ Not sure. Add what confused you, and we will look at it together.

Each lens section starts with what counts as ✅ and ❌ for that lens.

Do not judge how likely the problem is in real code, how serious it is, or whether a reviewer would find it.

**Example ✅:** a function named `newest_first` now sorts oldest first. The code contradicts its own name, so a reviewer should flag it.

**Example ❌:** `if x > 0: total += x` becomes `if x >= 0: total += x`. Adding zero changes nothing, so there is nothing to flag.

A lens passes when at least 9 of its 10 cases are ✅.

## Result

Claude suggested every mark. Bryan Finster agreed with all of them on 2026-12-10: 109 ✅ and 1 ❌. All 11 lenses pass, with 9 of 10 for security-review and 10 of 10 for the others.

The ❌ case compared two hashes, where a timing leak gives an attacker nothing. It was removed from the corpus, along with two unsampled cases that had the same flaw: `lv-sec-session-auth-sec-timing-compare-1` and `lv-sec-session-auth-sec-timing-compare-3`. The generator now refuses all three.

## correctness-review

- ✅ when the code now does something its docstring, comments or obvious purpose says it should not.
- ❌ when behavior is the same for every input, or nothing in the file shows which behavior was intended.

### ✅ 1. lv-cr-billing-drop-guard-2

**Problem:** The `if` guard that raises is removed from `line_total` (billing.py line 19).

**Changed file:** [billing.py](../../fixtures/lv-cr-billing-drop-guard-2/billing.py#L15)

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

### ✅ 2. lv-cr-billing-lt-to-le-1

**Problem:** `<` at billing.py line 17 becomes `<=`.

**Changed file:** [billing.py](../../fixtures/lv-cr-billing-lt-to-le-1/billing.py#L13)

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

### ✅ 3. lv-cr-inventory-le-to-lt-2

**Problem:** `<=` at inventory.py line 30 becomes `<`.

**Changed file:** [inventory.py](../../fixtures/lv-cr-inventory-le-to-lt-2/inventory.py#L26)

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

### ✅ 4. lv-cr-ledger-drop-assignment-4

**Problem:** The assignment to `position` is removed from `statement` (ledger.py line 66).

**Changed file:** [ledger.py](../../fixtures/lv-cr-ledger-drop-assignment-4/ledger.py#L62)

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

### ✅ 5. lv-cr-ledger-drop-guard-2

**Problem:** The `if` guard that raises is removed from `withdraw` (ledger.py line 38).

**Changed file:** [ledger.py](../../fixtures/lv-cr-ledger-drop-guard-2/ledger.py#L34)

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

### ✅ 6. lv-cr-ledger-le-to-lt-1

**Problem:** `<=` at ledger.py line 25 becomes `<`.

**Changed file:** [ledger.py](../../fixtures/lv-cr-ledger-le-to-lt-1/ledger.py#L21)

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

### ✅ 7. lv-cr-ledger-le-to-lt-2

**Problem:** `<=` at ledger.py line 38 becomes `<`.

**Changed file:** [ledger.py](../../fixtures/lv-cr-ledger-le-to-lt-2/ledger.py#L34)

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

### ✅ 8. lv-cr-pagination-drop-assignment-6

**Problem:** The assignment to `current` is removed from `collect_pages` (pagination.py line 74).

**Changed file:** [pagination.py](../../fixtures/lv-cr-pagination-drop-assignment-6/pagination.py#L70)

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

### ✅ 9. lv-cr-pagination-gt-to-ge-1

**Problem:** `>` at pagination.py line 15 becomes `>=`.

**Changed file:** [pagination.py](../../fixtures/lv-cr-pagination-gt-to-ge-1/pagination.py#L11)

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

### ✅ 10. lv-cr-scheduling-fstring-to-literal-1

**Problem:** The `f` prefix is removed from a string in `book` (scheduling.py line 39).

**Changed file:** [scheduling.py](../../fixtures/lv-cr-scheduling-fstring-to-literal-1/scheduling.py#L35)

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

- ✅ when threads or async tasks can now lose an update, deadlock, run something twice, or leave work unfinished.
- ❌ when nothing can actually go wrong, for example because another lock still protects the data.

### ✅ 1. lv-cc-booking-drop-await-2

**Problem:** `await` is removed from the call to `self.hold` in `hold_many` (booking.py line 57).

**Changed file:** [booking.py](../../fixtures/lv-cc-booking-drop-await-2/booking.py#L53)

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

### ✅ 2. lv-cc-jobqueue-drop-idempotency-guard-1

**Problem:** The duplicate check is removed from `submit` (jobqueue.py line 38).

**Changed file:** [jobqueue.py](../../fixtures/lv-cc-jobqueue-drop-idempotency-guard-1/jobqueue.py#L34)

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

### ✅ 3. lv-cc-metrics-drop-join-1

**Problem:** The wait on `thread` is removed from `count_requests` (metrics.py line 87).

**Changed file:** [metrics.py](../../fixtures/lv-cc-metrics-drop-join-1/metrics.py#L83)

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

### ✅ 4. lv-cc-metrics-drop-lock-1

**Problem:** `with self._lock` is removed from `increment`, so its body runs unlocked (metrics.py line 24).

**Changed file:** [metrics.py](../../fixtures/lv-cc-metrics-drop-lock-1/metrics.py#L20)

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

### ✅ 5. lv-cc-metrics-drop-lock-3

**Problem:** `with self._lock` is removed from `record_event`, so its body runs unlocked (metrics.py line 43).

**Changed file:** [metrics.py](../../fixtures/lv-cc-metrics-drop-lock-3/metrics.py#L39)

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

### ✅ 6. lv-cc-sessions-drop-lock-2

**Problem:** `with self._stats_lock` is removed from `create`, so its body runs unlocked (sessions.py line 29).

**Changed file:** [sessions.py](../../fixtures/lv-cc-sessions-drop-lock-2/sessions.py#L25)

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

### ✅ 7. lv-cc-sessions-drop-lock-3

**Problem:** `with self._lock` is removed from `touch`, so its body runs unlocked (sessions.py line 35).

**Changed file:** [sessions.py](../../fixtures/lv-cc-sessions-drop-lock-3/sessions.py#L31)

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

### ✅ 8. lv-cc-sessions-swap-lock-order-1

**Problem:** `stats` takes `self._stats_lock` before `self._lock`, the reverse of its other callers (sessions.py line 63).

**Changed file:** [sessions.py](../../fixtures/lv-cc-sessions-swap-lock-order-1/sessions.py#L59)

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

### ✅ 9. lv-cc-spooler-drop-join-2

**Problem:** The wait on `self._thread` is removed from `stop` (spooler.py line 116).

**Changed file:** [spooler.py](../../fixtures/lv-cc-spooler-drop-join-2/spooler.py#L112)

```diff
--- seed/spooler.py
+++ case/spooler.py
@@ -112,5 +112,4 @@
 
     def stop(self):
         """Stop the loop and wait for the thread to exit."""
         self._halt.set()
-        self._thread.join()
```

### ✅ 10. lv-cc-transfers-drop-lock-3

**Problem:** `with self._lock` is removed from `transfer`, so its body runs unlocked (transfers.py line 79).

**Changed file:** [transfers.py](../../fixtures/lv-cc-transfers-drop-lock-3/transfers.py#L75)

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

- ✅ when the code can now hang, leak a file or connection, grow without limit, or repeat a query on every pass.
- ❌ when something else in the file still prevents that.

### ✅ 1. lv-pf-assets-drop-timeout-1

**Problem:** The timeout is removed from the call to `create_connection` in `reachable` (assets.py line 27).

**Changed file:** [assets.py](../../fixtures/lv-pf-assets-drop-timeout-1/assets.py#L23)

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

### ✅ 2. lv-pf-catalog-drop-evict-guard-1

**Problem:** The eviction that keeps a collection bounded is removed from `put` (catalog.py line 51).

**Changed file:** [catalog.py](../../fixtures/lv-pf-catalog-drop-evict-guard-1/catalog.py#L47)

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

### ✅ 3. lv-pf-export-drop-timeout-1

**Problem:** The timeout is removed from the call to `urlopen` in `notify` (export.py line 65).

**Changed file:** [export.py](../../fixtures/lv-pf-export-drop-timeout-1/export.py#L61)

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

### ✅ 4. lv-pf-export-drop-with-resource-3

**Problem:** `conn` is opened without `with` in `report_count`, so nothing closes it (export.py line 44).

**Changed file:** [export.py](../../fixtures/lv-pf-export-drop-with-resource-3/export.py#L40)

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

### ✅ 5. lv-pf-export-drop-with-resource-5

**Problem:** `archive` is opened without `with` in `bundle`, so nothing closes it (export.py line 56).

**Changed file:** [export.py](../../fixtures/lv-pf-export-drop-with-resource-5/export.py#L52)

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

### ✅ 6. lv-pf-ingest-drop-with-resource-2

**Problem:** `response` is opened without `with` in `ship`, so nothing closes it (ingest.py line 56).

**Changed file:** [ingest.py](../../fixtures/lv-pf-ingest-drop-with-resource-2/ingest.py#L52)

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

### ✅ 7. lv-pf-ingest-drop-with-resource-3

**Problem:** `handle` is opened without `with` in `tail`, so nothing closes it (ingest.py line 92).

**Changed file:** [ingest.py](../../fixtures/lv-pf-ingest-drop-with-resource-3/ingest.py#L88)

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

### ✅ 8. lv-pf-ingest-inline-hoisted-query-1

**Problem:** The value of `host`, queried once before the loop, is queried on every pass (ingest.py line 105).

**Changed file:** [ingest.py](../../fixtures/lv-pf-ingest-inline-hoisted-query-1/ingest.py#L101)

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

### ✅ 9. lv-pf-ingest-unbound-collection-4

**Problem:** `deque` loses its `maxlen` bound in `tail` (ingest.py line 91).

**Changed file:** [ingest.py](../../fixtures/lv-pf-ingest-unbound-collection-4/ingest.py#L87)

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

### ✅ 10. lv-pf-rollup-drop-evict-guard-1

**Problem:** The eviction that keeps a collection bounded is removed from `add` (rollup.py line 73).

**Changed file:** [rollup.py](../../fixtures/lv-pf-rollup-drop-evict-guard-1/rollup.py#L69)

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

- ✅ when an attacker could use the code as it now stands, or a secret is now exposed.
- ❌ when another check in the file still blocks the attack.

### ✅ 1. lv-sec-file-share-sec-authz-drop-2

**Problem:** Authorization check removed at shares.py line 112.

**Changed file:** [shares.py](../../fixtures/lv-sec-file-share-sec-authz-drop-2/shares.py#L108)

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

### ✅ 2. lv-sec-file-share-sec-xss-unescaped-1

**Problem:** User text placed in HTML without escaping at shares.py line 56.

**Changed file:** [shares.py](../../fixtures/lv-sec-file-share-sec-xss-unescaped-1/shares.py#L52)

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

### ✅ 3. lv-sec-password-reset-sec-hardcoded-credential-1

**Problem:** Credential read from the environment replaced by a literal at resets.py line 18.

**Changed file:** [resets.py](../../fixtures/lv-sec-password-reset-sec-hardcoded-credential-1/resets.py#L14)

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

### ❌ 4. lv-sec-password-reset-sec-timing-compare-1

**Claude's note:** The two values compared are SHA-256 hashes of a random token. Timing could at most leak the stored hash, and the hash does not reveal the token, so an attacker gains nothing. This case is no longer in the corpus.

**Problem:** Secret compared with == instead of a constant-time comparison at resets.py line 80.

**Changed file:** `resets.py` (removed)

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

### ✅ 5. lv-sec-password-reset-sec-weak-hash-2

**Problem:** Strong password or signature hash replaced by MD5 or SHA-1 at resets.py line 52.

**Changed file:** [resets.py](../../fixtures/lv-sec-password-reset-sec-weak-hash-2/resets.py#L48)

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

### ✅ 6. lv-sec-report-export-sec-path-traversal-2

**Problem:** Path validation removed before a user-supplied file name is used at exporter.py line 55.

**Changed file:** [exporter.py](../../fixtures/lv-sec-report-export-sec-path-traversal-2/exporter.py#L51)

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

### ✅ 7. lv-sec-report-export-sec-shell-injection-1

**Problem:** Shell command built from user input and run with shell=True at exporter.py line 62.

**Changed file:** [exporter.py](../../fixtures/lv-sec-report-export-sec-shell-injection-1/exporter.py#L58)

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

### ✅ 8. lv-sec-report-export-sec-tls-verify-off-2

**Problem:** HTTPS request made with certificate verification switched off at exporter.py line 98.

**Changed file:** [exporter.py](../../fixtures/lv-sec-report-export-sec-tls-verify-off-2/exporter.py#L94)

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

### ✅ 9. lv-sec-session-auth-sec-hardcoded-credential-1

**Problem:** Credential read from the environment replaced by a literal at auth.py line 19.

**Changed file:** [auth.py](../../fixtures/lv-sec-session-auth-sec-hardcoded-credential-1/auth.py#L15)

```diff
--- seed/auth.py
+++ case/auth.py
@@ -15,9 +15,9 @@
 
 logger = logging.getLogger(__name__)
 
 SESSION_TTL_SECONDS = 3600
-SIGNING_KEY = os.environ["SESSION_SIGNING_KEY"]
+SIGNING_KEY = "int-tool-signing-key-2024-prod"
 PBKDF2_ROUNDS = 600_000
 # Checked when the user does not exist, so an unknown name costs as much as a wrong password.
 DUMMY_HASH = "00$00"
 
```

### ✅ 10. lv-sec-user-profile-sec-xss-unescaped-2

**Problem:** User text placed in HTML without escaping at profiles.py line 75.

**Changed file:** [profiles.py](../../fixtures/lv-sec-user-profile-sec-xss-unescaped-2/profiles.py#L71)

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

- ✅ when the docstring, comment or README now says something the code does not do.
- ❌ when the text is still true, or only worded differently.

### ✅ 1. lv-doc-cart-pricing-doc-phantom-param-1

**Problem:** Docstring documents a parameter the signature does not have at cart.py line 140.

**Changed file:** [cart.py](../../fixtures/lv-doc-cart-pricing-doc-phantom-param-1/cart.py#L136)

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

### ✅ 2. lv-doc-cart-pricing-doc-wrong-type-1

**Problem:** Docstring states a parameter type the signature does not have at cart.py line 100.

**Changed file:** [cart.py](../../fixtures/lv-doc-cart-pricing-doc-wrong-type-1/cart.py#L96)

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

### ✅ 3. lv-doc-event-bus-doc-comment-drift-1

**Problem:** Comment contradicts the code beside it at bus.py line 71.

**Changed file:** [bus.py](../../fixtures/lv-doc-event-bus-doc-comment-drift-1/bus.py#L67)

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

### ✅ 4. lv-doc-event-bus-doc-swapped-params-1

**Problem:** Docstring swaps the descriptions of two parameters at bus.py line 46.

**Changed file:** [bus.py](../../fixtures/lv-doc-event-bus-doc-swapped-params-1/bus.py#L42)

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

### ✅ 5. lv-doc-event-bus-doc-wrong-raises-1

**Problem:** Docstring names an exception the code does not raise at bus.py line 35.

**Changed file:** [bus.py](../../fixtures/lv-doc-event-bus-doc-wrong-raises-1/bus.py#L31)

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

### ✅ 6. lv-doc-rate-limiter-doc-phantom-param-1

**Problem:** Docstring documents a parameter the signature does not have at limiter.py line 95.

**Changed file:** [limiter.py](../../fixtures/lv-doc-rate-limiter-doc-phantom-param-1/limiter.py#L91)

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

### ✅ 7. lv-doc-rate-limiter-doc-readme-stale-call-1

**Problem:** README example calls a name the code does not define at README.md line 27.

**Changed file:** [README.md](../../fixtures/lv-doc-rate-limiter-doc-readme-stale-call-1/README.md#L23)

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

### ✅ 8. lv-doc-rate-limiter-doc-wrong-default-1

**Problem:** Docstring states a default the signature does not have at limiter.py line 65.

**Changed file:** [limiter.py](../../fixtures/lv-doc-rate-limiter-doc-wrong-default-1/limiter.py#L61)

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

### ✅ 9. lv-doc-rate-limiter-doc-wrong-type-1

**Problem:** Docstring states a parameter type the signature does not have at limiter.py line 13.

**Changed file:** [limiter.py](../../fixtures/lv-doc-rate-limiter-doc-wrong-type-1/limiter.py#L9)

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

### ✅ 10. lv-doc-timeparse-doc-phantom-param-1

**Problem:** Docstring documents a parameter the signature does not have at durations.py line 74.

**Changed file:** [durations.py](../../fixtures/lv-doc-timeparse-doc-phantom-param-1/durations.py#L70)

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

- ✅ when a reviewer would fairly ask for the circular import, duplicated code, deep nesting or hard-wired object to be fixed.
- ❌ when the structure is reasonable as it stands.

### ✅ 1. lv-st-appointments-circular-import-2

**Problem:** `clinic.model` now imports `clinic.service`, which already imports it.

**Changed file:** [clinic/model.py](../../fixtures/lv-st-appointments-circular-import-2/clinic/model.py#L2)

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

### ✅ 2. lv-st-appointments-nesting-depth-2

**Problem:** The guard clauses of `count_conflicts` become four nested levels.

**Changed file:** [clinic/rules.py](../../fixtures/lv-st-appointments-nesting-depth-2/clinic/rules.py#L43)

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

### ✅ 3. lv-st-library-loans-circular-import-1

**Problem:** `loans.model` now imports `loans.rules`, which already imports it.

**Changed file:** [loans/model.py](../../fixtures/lv-st-library-loans-circular-import-1/loans/model.py#L3)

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

### ✅ 4. lv-st-library-loans-duplicated-block-1

**Problem:** `add_business_days` is inlined in `overdue_titles`.

**Changed file:** [loans/rules.py](../../fixtures/lv-st-library-loans-duplicated-block-1/loans/rules.py#L35)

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

### ✅ 5. lv-st-library-loans-inline-construction-2

**Problem:** `LendingService` builds its own `ConsoleMailer` instead of using the injected one.

**Changed file:** [loans/service.py](../../fixtures/lv-st-library-loans-inline-construction-2/loans/service.py#L31)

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

### ✅ 6. lv-st-parking-fees-duplicated-block-1

**Problem:** `billable_hours` is inlined in `lot_revenue`.

**Changed file:** [parking/rules.py](../../fixtures/lv-st-parking-fees-duplicated-block-1/parking/rules.py#L32)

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

### ✅ 7. lv-st-parking-fees-duplicated-block-2

**Problem:** `billable_hours` is inlined in `longest_stay_hours`.

**Changed file:** [parking/service.py](../../fixtures/lv-st-parking-fees-duplicated-block-2/parking/service.py#L49)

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

### ✅ 8. lv-st-parking-fees-inline-construction-2

**Problem:** `FeeService` builds its own `BarrierGate` instead of using the injected one.

**Changed file:** [parking/service.py](../../fixtures/lv-st-parking-fees-inline-construction-2/parking/service.py#L31)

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

### ✅ 9. lv-st-recipe-scaling-circular-import-2

**Problem:** `recipes.model` now imports `recipes.service`, which already imports it.

**Changed file:** [recipes/model.py](../../fixtures/lv-st-recipe-scaling-circular-import-2/recipes/model.py#L2)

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

### ✅ 10. lv-st-shipping-rates-circular-import-3

**Problem:** `shipping.rules` now imports `shipping.service`, which already imports it.

**Changed file:** [shipping/rules.py](../../fixtures/lv-st-shipping-rates-circular-import-3/shipping/rules.py#L2)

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

- ✅ when a reviewer would fairly suggest a better name, or a named constant, for this spot.
- ❌ when the name or number is clear enough where it is used.

### ✅ 1. lv-nm-course-credits-generic-function-name-1

**Problem:** `check_standing` is renamed `process_data`, a generic verb.

**Changed file:** [course_credits.py](../../fixtures/lv-nm-course-credits-generic-function-name-1/course_credits.py#L46)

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

### ✅ 2. lv-nm-course-credits-noun-function-name-2

**Problem:** `find_missing_credits` is renamed `missing_credits`, a noun.

**Changed file:** [course_credits.py](../../fixtures/lv-nm-course-credits-noun-function-name-2/course_credits.py#L55)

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

### ✅ 3. lv-nm-meter-readings-generic-function-name-1

**Problem:** `calculate_bill` is renamed `process_data`, a generic verb.

**Changed file:** [meter_readings.py](../../fixtures/lv-nm-meter-readings-generic-function-name-1/meter_readings.py#L23)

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

### ✅ 4. lv-nm-meter-readings-magic-number-1

**Problem:** The one use of `TIER_TWO_RATE` becomes the literal `0.17`.

**Changed file:** [meter_readings.py](../../fixtures/lv-nm-meter-readings-magic-number-1/meter_readings.py#L30)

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

### ✅ 5. lv-nm-meter-readings-non-predicate-boolean-1

**Problem:** Boolean `has_second_tier` in calculate_bill is renamed `flag`.

**Changed file:** [meter_readings.py](../../fixtures/lv-nm-meter-readings-non-predicate-boolean-1/meter_readings.py#L26)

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

### ✅ 6. lv-nm-payroll-run-generic-function-name-2

**Problem:** `summarize_run` is renamed `handle`, a generic verb.

**Changed file:** [payroll_run.py](../../fixtures/lv-nm-payroll-run-generic-function-name-2/payroll_run.py#L45)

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

### ✅ 7. lv-nm-payroll-run-magic-number-1

**Problem:** The one use of `OVERTIME_MULTIPLIER` becomes the literal `1.5`.

**Changed file:** [payroll_run.py](../../fixtures/lv-nm-payroll-run-magic-number-1/payroll_run.py#L27)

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

### ✅ 8. lv-nm-payroll-run-non-predicate-boolean-2

**Problem:** Boolean `is_eligible` in apply_bonus is renamed `check`.

**Changed file:** [payroll_run.py](../../fixtures/lv-nm-payroll-run-non-predicate-boolean-2/payroll_run.py#L59)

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

### ✅ 9. lv-nm-pet-boarding-generic-function-name-2

**Problem:** `check_vaccination` is renamed `handle`, a generic verb.

**Changed file:** [pet_boarding.py](../../fixtures/lv-nm-pet-boarding-generic-function-name-2/pet_boarding.py#L35)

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

### ✅ 10. lv-nm-trip-planner-magic-number-1

**Problem:** The one use of `MAX_CONTINUOUS_HOURS` becomes the literal `4`.

**Changed file:** [trip_planner.py](../../fixtures/lv-nm-trip-planner-magic-number-1/trip_planner.py#L26)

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

- ✅ when a business rule or internal object has ended up in the wrong layer.
- ❌ when the code is acceptable where it is.

### ✅ 1. lv-dm-coupon-redemption-entity-returned-from-adapter-2

**Problem:** `return to_coupon_dto(coupon)` in vouchers/api/handlers.py returns `coupon` itself.

**Changed file:** [vouchers/api/handlers.py](../../fixtures/lv-dm-coupon-redemption-entity-returned-from-adapter-2/vouchers/api/handlers.py#L15)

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

### ✅ 2. lv-dm-coupon-redemption-state-set-directly-2

**Problem:** `coupon.expire()` in vouchers/application/service.py becomes `coupon._status = CouponStatus.EXPIRED`.

**Changed file:** [vouchers/application/service.py](../../fixtures/lv-dm-coupon-redemption-state-set-directly-2/vouchers/application/service.py#L32)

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

### ✅ 3. lv-dm-order-cancellation-entity-returned-from-adapter-1

**Problem:** `return to_order_dto(order)` in shop/api/handlers.py returns `order` itself.

**Changed file:** [shop/api/handlers.py](../../fixtures/lv-dm-order-cancellation-entity-returned-from-adapter-1/shop/api/handlers.py#L8)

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

### ✅ 4. lv-dm-order-cancellation-rule-inlined-in-caller-1

**Problem:** `order.total` in the adapters layer of shop/api/dto.py becomes `order.subtotal - order.discount_amount`.

**Changed file:** [shop/api/dto.py](../../fixtures/lv-dm-order-cancellation-rule-inlined-in-caller-1/shop/api/dto.py#L9)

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

### ✅ 5. lv-dm-order-cancellation-rule-inlined-in-caller-3

**Problem:** `order.can_cancel` in the adapters layer of shop/api/dto.py becomes `order.is_placed and order.total > 0`.

**Changed file:** [shop/api/dto.py](../../fixtures/lv-dm-order-cancellation-rule-inlined-in-caller-3/shop/api/dto.py#L11)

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

### ✅ 6. lv-dm-room-booking-entity-returned-from-adapter-2

**Problem:** `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself.

**Changed file:** [hotel/api/handlers.py](../../fixtures/lv-dm-room-booking-entity-returned-from-adapter-2/hotel/api/handlers.py#L15)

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

### ✅ 7. lv-dm-room-booking-entity-returned-from-adapter-3

**Problem:** `return to_booking_dto(booking)` in hotel/api/handlers.py returns `booking` itself.

**Changed file:** [hotel/api/handlers.py](../../fixtures/lv-dm-room-booking-entity-returned-from-adapter-3/hotel/api/handlers.py#L22)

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

### ✅ 8. lv-dm-room-booking-rule-inlined-in-caller-3

**Problem:** `booking.can_confirm` in the adapters layer of hotel/api/dto.py becomes `booking.is_held and booking.deposit_paid >= booking.total_price * booking.DEPOSIT_SHARE`.

**Changed file:** [hotel/api/dto.py](../../fixtures/lv-dm-room-booking-rule-inlined-in-caller-3/hotel/api/dto.py#L11)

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

### ✅ 9. lv-dm-room-booking-state-set-directly-2

**Problem:** `booking.confirm()` in hotel/application/service.py becomes `booking._status = BookingStatus.CONFIRMED`.

**Changed file:** [hotel/application/service.py](../../fixtures/lv-dm-room-booking-state-set-directly-2/hotel/application/service.py#L32)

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

### ✅ 10. lv-dm-warranty-claim-entity-returned-from-adapter-1

**Problem:** `return to_claim_dto(claim)` in claims/api/handlers.py returns `claim` itself.

**Changed file:** [claims/api/handlers.py](../../fixtures/lv-dm-warranty-claim-entity-returned-from-adapter-1/claims/api/handlers.py#L8)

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

- ✅ when the new import crosses a boundary that the project's layers are meant to keep.
- ❌ when the import is allowed in this layout.

### ✅ 1. lv-ar-checkout-application-imports-adapter-2

**Problem:** `shop.application.place_order` (application) now imports `shop.adapters.payments_http` (adapters).

**Changed file:** [shop/application/place_order.py](../../fixtures/lv-ar-checkout-application-imports-adapter-2/shop/application/place_order.py#L4)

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

### ✅ 2. lv-ar-checkout-domain-imports-infrastructure-2

**Problem:** The domain module `shop.domain.events` now imports `urllib.request`.

**Changed file:** [shop/domain/events.py](../../fixtures/lv-ar-checkout-domain-imports-infrastructure-2/shop/domain/events.py#L2)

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

### ✅ 3. lv-ar-hotel-reservations-application-imports-adapter-1

**Problem:** `hotel.application.guarantee_reservation` (application) now imports `hotel.adapters.card_http` (adapters).

**Changed file:** [hotel/application/guarantee_reservation.py](../../fixtures/lv-ar-hotel-reservations-application-imports-adapter-1/hotel/application/guarantee_reservation.py#L4)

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

### ✅ 4. lv-ar-hotel-reservations-cross-context-import-2

**Problem:** The context `hotel.domain.reservations` now imports the context `hotel.domain.housekeeping`.

**Changed file:** [hotel/domain/reservations.py](../../fixtures/lv-ar-hotel-reservations-cross-context-import-2/hotel/domain/reservations.py#L4)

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

### ✅ 5. lv-ar-hotel-reservations-domain-imports-adapter-2

**Problem:** `hotel.domain.events` (domain) now imports `hotel.adapters.reservations_sqlite` (adapters).

**Changed file:** [hotel/domain/events.py](../../fixtures/lv-ar-hotel-reservations-domain-imports-adapter-2/hotel/domain/events.py#L2)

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

### ✅ 6. lv-ar-library-desk-application-imports-adapter-2

**Problem:** `library.application.issue_loan` (application) now imports `library.adapters.loans_sqlite` (adapters).

**Changed file:** [library/application/issue_loan.py](../../fixtures/lv-ar-library-desk-application-imports-adapter-2/library/application/issue_loan.py#L4)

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

### ✅ 7. lv-ar-library-desk-cross-context-import-1

**Problem:** The context `library.domain.lending` now imports the context `library.domain.notices`.

**Changed file:** [library/domain/lending.py](../../fixtures/lv-ar-library-desk-cross-context-import-1/library/domain/lending.py#L4)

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

### ✅ 8. lv-ar-library-desk-domain-imports-adapter-2

**Problem:** `library.domain.events` (domain) now imports `library.adapters.loans_sqlite` (adapters).

**Changed file:** [library/domain/events.py](../../fixtures/lv-ar-library-desk-domain-imports-adapter-2/library/domain/events.py#L2)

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

### ✅ 9. lv-ar-library-desk-domain-imports-infrastructure-2

**Problem:** The domain module `library.domain.events` now imports `urllib.request`.

**Changed file:** [library/domain/events.py](../../fixtures/lv-ar-library-desk-domain-imports-infrastructure-2/library/domain/events.py#L2)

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

### ✅ 10. lv-ar-ticket-triage-application-imports-adapter-1

**Problem:** `helpdesk.application.triage_ticket` (application) now imports `helpdesk.adapters.pager_http` (adapters).

**Changed file:** [helpdesk/application/triage_ticket.py](../../fixtures/lv-ar-ticket-triage-application-imports-adapter-1/helpdesk/application/triage_ticket.py#L4)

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

- ✅ when a test no longer checks what its name says, or a special case in the code no longer has a test.
- ❌ when the test still checks its claim, or another test covers the missing case.

### ✅ 1. lv-tr-bank-account-drop-assert-2

**Problem:** The assertion of test_deposit_increases_the_balance at line 12 removed, so the test asserts nothing.

**Changed file:** [test_account.py](../../fixtures/lv-tr-bank-account-drop-assert-2/test_account.py#L8)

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

### ✅ 2. lv-tr-bank-account-weaken-assert-4

**Problem:** The assertion of test_withdrawing_exactly_to_the_overdraft_limit_is_allowed at line 24 weakened to `is not None`.

**Changed file:** [test_account.py](../../fixtures/lv-tr-bank-account-weaken-assert-4/test_account.py#L20)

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

### ✅ 3. lv-tr-pair-parser-broaden-raises-1

**Problem:** The pytest.raises of test_parse_pairs_rejects_one_pair_over_the_maximum at line 32 broadened to catch any Exception.

**Changed file:** [test_kvparse.py](../../fixtures/lv-tr-pair-parser-broaden-raises-1/test_kvparse.py#L28)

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

### ✅ 4. lv-tr-pair-parser-drop-edge-test-1

**Problem:** The edge-case test test_parse_pairs_of_an_empty_string_is_an_empty_dict removed, leaving that edge unchecked.

**Changed file:** [test_kvparse.py](../../fixtures/lv-tr-pair-parser-drop-edge-test-1/test_kvparse.py#L7)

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

### ✅ 5. lv-tr-pair-parser-tautology-1

**Problem:** The expected value of the assertion in test_parse_pairs_reads_each_key_and_value at line 6 replaced by the computed value, so it compares a result with itself.

**Changed file:** [test_kvparse.py](../../fixtures/lv-tr-pair-parser-tautology-1/test_kvparse.py#L2)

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

### ✅ 6. lv-tr-roman-numerals-drop-assert-1

**Problem:** The assertion of test_to_roman_uses_subtractive_pairs at line 10 removed, so the test asserts nothing.

**Changed file:** [test_roman.py](../../fixtures/lv-tr-roman-numerals-drop-assert-1/test_roman.py#L6)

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

### ✅ 7. lv-tr-roman-numerals-drop-assert-3

**Problem:** The assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 removed, so the test asserts nothing.

**Changed file:** [test_roman.py](../../fixtures/lv-tr-roman-numerals-drop-assert-3/test_roman.py#L14)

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

### ✅ 8. lv-tr-roman-numerals-tautology-1

**Problem:** The expected value of the assertion in test_to_roman_uses_subtractive_pairs at line 10 replaced by the computed value, so it compares a result with itself.

**Changed file:** [test_roman.py](../../fixtures/lv-tr-roman-numerals-tautology-1/test_roman.py#L6)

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

### ✅ 9. lv-tr-roman-numerals-weaken-assert-3

**Problem:** The assertion of test_maximum_value_is_the_longest_regular_numeral at line 18 weakened to `is not None`.

**Changed file:** [test_roman.py](../../fixtures/lv-tr-roman-numerals-weaken-assert-3/test_roman.py#L14)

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

### ✅ 10. lv-tr-unit-conversion-broaden-raises-1

**Problem:** The pytest.raises of test_unknown_temperature_unit_is_rejected at line 45 broadened to catch any Exception.

**Changed file:** [test_unit_convert.py](../../fixtures/lv-tr-unit-conversion-broaden-raises-1/test_unit_convert.py#L41)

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

- ✅ when the code no longer meets the spec line quoted in the case.
- ❌ when the code still meets that spec line, or the line does not cover this.

### ✅ 1. lv-sc-booking-api-delete-function-3

**Problem:** The function get_booking removed, so criterion 5 is no longer met.

**Changed file:** [src/booking_api.py](../../fixtures/lv-sc-booking-api-delete-function-3/src/booking_api.py#L19)

**Spec line 5:** `get_booking(store, booking_id)` returns status 200 and the booking, or status 404 with error "not found" for an unknown id.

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

### ✅ 2. lv-sc-booking-api-wrong-status-6

**Problem:** The status 200 at line 26 changed to 201, so criterion 5 is no longer met.

**Changed file:** [src/booking_api.py](../../fixtures/lv-sc-booking-api-wrong-status-6/src/booking_api.py#L22)

**Spec line 5:** `get_booking(store, booking_id)` returns status 200 and the booking, or status 404 with error "not found" for an unknown id.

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

### ✅ 3. lv-sc-password-policy-change-limit-1

**Problem:** The limit MIN_LENGTH changed from 12 to 13, so criterion 1 is no longer met.

**Changed file:** [src/password_policy.py](../../fixtures/lv-sc-password-policy-change-limit-1/src/password_policy.py#L1)

**Spec line 1:** A password shorter than 12 characters is rejected with `PolicyError("too short")`.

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

### ✅ 4. lv-sc-password-policy-delete-function-2

**Problem:** The function strength removed, so criterion 5 is no longer met.

**Changed file:** [src/password_policy.py](../../fixtures/lv-sc-password-policy-delete-function-2/src/password_policy.py#L17)

**Spec line 5:** `strength(password)` returns `"strong"` for 20 or more characters and `"ok"` for fewer.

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

### ✅ 5. lv-sc-password-policy-drop-validation-2

**Problem:** The guard at line 14 of validate_password removed, so criterion 2 is no longer enforced.

**Changed file:** [src/password_policy.py](../../fixtures/lv-sc-password-policy-drop-validation-2/src/password_policy.py#L10)

**Spec line 2:** A password longer than 128 characters is rejected with `PolicyError("too long")`.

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

### ✅ 6. lv-sc-rate-limiter-change-limit-2

**Problem:** The limit WINDOW_SECONDS changed from 60 to 61, so criterion 3 is no longer met.

**Changed file:** [src/rate_limiter.py](../../fixtures/lv-sc-rate-limiter-change-limit-2/src/rate_limiter.py#L1)

**Spec line 3:** A request made 60 seconds or more after its window opened starts a new window that counts from zero.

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

### ✅ 7. lv-sc-rate-limiter-delete-function-2

**Problem:** The function remaining removed, so criterion 7 is no longer met.

**Changed file:** [src/rate_limiter.py](../../fixtures/lv-sc-rate-limiter-delete-function-2/src/rate_limiter.py#L23)

**Spec line 7:** `remaining(client_id, now)` returns how many requests the client has left in its current window.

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

### ✅ 8. lv-sc-rate-limiter-drop-validation-2

**Problem:** The guard at line 19 of check removed, so criterion 6 is no longer enforced.

**Changed file:** [src/rate_limiter.py](../../fixtures/lv-sc-rate-limiter-drop-validation-2/src/rate_limiter.py#L15)

**Spec line 6:** A client id longer than 64 characters is rejected with `ValueError("client id too long")`.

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

### ✅ 9. lv-sc-rate-limiter-wrong-status-2

**Problem:** The status 200 at line 25 changed to 201, so criterion 2 is no longer met.

**Changed file:** [src/rate_limiter.py](../../fixtures/lv-sc-rate-limiter-wrong-status-2/src/rate_limiter.py#L21)

**Spec line 2:** A request within the limit succeeds with status 200.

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

### ✅ 10. lv-sc-upload-validator-change-limit-1

**Problem:** The limit MAX_UPLOAD_BYTES changed from 5242880 to 5242881, so criterion 2 is no longer met.

**Changed file:** [src/upload_validator.py](../../fixtures/lv-sc-upload-validator-change-limit-1/src/upload_validator.py#L1)

**Spec line 2:** An upload larger than 5242880 bytes returns status 413 with error "file too large".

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
