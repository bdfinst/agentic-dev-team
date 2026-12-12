# Batch-2 label check: JS and component lenses

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet.

## How to mark a case

1. Read **Problem**, then the diff. Red is the original line and green is the changed line.
2. Ask: **if I saw only the changed version, would I want a reviewer to flag this?** The reviewer sees the whole changed version and never the original or the diff.
3. Claude put a suggested mark in every heading. Change each one you disagree with:
   - ✅ Yes, it is a real problem, even a small one.
   - ❌ No, it is harmless, or nobody could tell from the file that it is wrong. Add a few words on why.
   - ❓ Not sure. Add what confused you.

Do not judge how likely the problem is in real code, how serious it is, or whether a reviewer would find it.

A lens passes when at least 9 of its 10 cases are ✅.

Each lens sample is every n-th finding case of the lens, in name order, where n is the finding-case count divided by 10 (rounded down), so the sample is the same on every run.

## Result

Suggested marks only. Not yet reviewed by a person.


## js-fp-review

- ✅ when the changed code now mutates something the caller owns or a module-level value, does hidden work (a log, a clock or random read, a global write) in a value-returning function, or uses `let`, `var` or a forwarding wrapper where the contract asks for `const` or a bare reference.
- ❌ when the original and the change behave and read the same, or the changed value is local to the function.

### ✅ 1. lv-fp-feed-filters-fp-array-push-1

**Problem:** Push or an in-place write on an array the caller owns at filters.mjs line 11.

**Changed file:** [filters.mjs](../../fixtures/lv-fp-feed-filters-fp-array-push-1/filters.mjs)

```diff
--- seed/filters.mjs
+++ case/filters.mjs
@@ -8,7 +8,8 @@
 }
 
 export function appendPost(posts, post) {
-  return [...posts, post];
+  posts.push(post);
+  return posts;
 }
 
 export function newestPosts(posts) {
```

### ✅ 2. lv-fp-feed-filters-fp-param-delete-1

**Problem:** Delete on a parameter instead of building a new object at filters.mjs line 37.

**Changed file:** [filters.mjs](../../fixtures/lv-fp-feed-filters-fp-param-delete-1/filters.mjs)

```diff
--- seed/filters.mjs
+++ case/filters.mjs
@@ -34,8 +34,8 @@
 }
 
 export function withoutBody(post) {
-  const { body: _body, ...summary } = post;
-  return summary;
+  delete post.body;
+  return post;
 }
 
 export function withPrefs(base, prefs) {
```

### ✅ 3. lv-fp-form-rules-fp-nondeterministic-1

**Problem:** A clock or random read replaces a declared input at rules.js line 64.

**Changed file:** [rules.js](../../fixtures/lv-fp-form-rules-fp-nondeterministic-1/rules.js)

```diff
--- seed/rules.js
+++ case/rules.js
@@ -61,8 +61,8 @@
   return hasDigit + hasUpper + longEnough;
 }
 
-export function isExpired(session, now) {
-  return session.expiresAt <= now;
+export function isExpired(session) {
+  return session.expiresAt <= Date.now();
 }
 
 export function toMessage(error) {
```

### ✅ 4. lv-fp-inventory-stock-fp-buried-effect-1

**Problem:** Console logging buried in a value-returning function at inventory.ts line 56.

**Changed file:** [inventory.ts](../../fixtures/lv-fp-inventory-stock-fp-buried-effect-1/inventory.ts)

```diff
--- seed/inventory.ts
+++ case/inventory.ts
@@ -53,6 +53,7 @@
 }
 
 export function needsReorder(item: StockItem): boolean {
+  console.log("reorder check", item.sku);
   return item.onHand <= item.reorderAt;
 }
```

### ✅ 5. lv-fp-invoice-totals-fp-array-splice-1

**Problem:** Splice on an array parameter instead of slice and spread at invoice.ts line 32.

**Changed file:** [invoice.ts](../../fixtures/lv-fp-invoice-totals-fp-array-splice-1/invoice.ts)

```diff
--- seed/invoice.ts
+++ case/invoice.ts
@@ -29,7 +29,8 @@
 }
 
 export function dropLine(lines: Line[], index: number): Line[] {
-  return [...lines.slice(0, index), ...lines.slice(index + 1)];
+  lines.splice(index, 1);
+  return lines;
 }
 
 export function lineCents(line: Line): number {
```

### ✅ 6. lv-fp-playlist-queue-fp-array-push-2

**Problem:** Push or an in-place write on an array the caller owns at queue.ts line 55.

**Changed file:** [queue.ts](../../fixtures/lv-fp-playlist-queue-fp-array-push-2/queue.ts)

```diff
--- seed/queue.ts
+++ case/queue.ts
@@ -52,7 +52,8 @@
 }
 
 export function withJingles(tracks: Track[]): Track[] {
-  return [...INTRO_JINGLES, ...tracks];
+  INTRO_JINGLES.push(...tracks);
+  return INTRO_JINGLES;
 }
 
 export function runtimeSeconds(tracks: Track[]): number {
```

### ✅ 7. lv-fp-playlist-queue-fp-point-free-wrapper-1

**Problem:** An arrow that only forwards its argument to a named function at queue.ts line 78.

**Changed file:** [queue.ts](../../fixtures/lv-fp-playlist-queue-fp-point-free-wrapper-1/queue.ts)

```diff
--- seed/queue.ts
+++ case/queue.ts
@@ -75,7 +75,7 @@
 }
 
 export function titles(tracks: Track[]): string[] {
-  return tracks.map(trackTitle);
+  return tracks.map((track) => trackTitle(track));
 }
 
 export function nextUp(queue: Queue): Track | undefined {
```

### ✅ 8. lv-fp-route-planner-fp-object-assign-1

**Problem:** Object.assign into an existing object instead of a new target at routes.ts line 54.

**Changed file:** [routes.ts](../../fixtures/lv-fp-route-planner-fp-object-assign-1/routes.ts)

```diff
--- seed/routes.ts
+++ case/routes.ts
@@ -51,7 +51,7 @@
 }
 
 export function overrideRoute(route: Route, overrides: Partial<Route>): Route {
-  return { ...route, ...overrides };
+  return Object.assign(route, overrides);
 }
 
 export function checklist(extra: string[]): string[] {
```

### ✅ 9. lv-fp-settings-merge-fp-global-state-1

**Problem:** A global written from a pure function at settings.ts line 78.

**Changed file:** [settings.ts](../../fixtures/lv-fp-settings-merge-fp-global-state-1/settings.ts)

```diff
--- seed/settings.ts
+++ case/settings.ts
@@ -75,5 +75,6 @@
 
 export function address(settings: Settings): string {
   const origin = `${settings.host}:${settings.port}`;
+  (globalThis as any).lastOrigin = origin;
   return `http://${origin}`;
 }
```

### ✅ 10. lv-fp-shift-roster-fp-array-shift-1

**Problem:** Shift, pop or unshift on an array parameter at roster.ts line 36.

**Changed file:** [roster.ts](../../fixtures/lv-fp-shift-roster-fp-array-shift-1/roster.ts)

```diff
--- seed/roster.ts
+++ case/roster.ts
@@ -33,7 +33,8 @@
 }
 
 export function popLast(shifts: Shift[]): Shift[] {
-  return shifts.slice(0, -1);
+  shifts.pop();
+  return shifts;
 }
 
 export function insertFirst(shifts: Shift[], shift: Shift): Shift[] {
```


## component-architecture-review

- ✅ when the change leaves a shared component out of the library barrel, bypasses the barrel, rebuilds a shared primitive inline, copies a row component so three copies exist, or threads a prop through three components that never use it.
- ❌ when the change is harmless or a reviewer could not tell from the file that anything is wrong.

### ✅ 1. lv-ca-bookings-ca-barrel-omits-1

**Problem:** A shared component dropped from the library barrel at ui/index.ts line 3.

**Changed file:** [ui/index.ts](../../fixtures/lv-ca-bookings-ca-barrel-omits-1/ui/index.ts)

```diff
--- seed/ui/index.ts
+++ case/ui/index.ts
@@ -1,3 +1,3 @@
 export { Button, TextField } from "./controls";
 export { Badge, EmptyState, Panel } from "./display";
-export { Spinner, Tooltip } from "./feedback";
+export { Tooltip } from "./feedback";
```

### ✅ 2. lv-ca-bookings-ca-inline-primitive-3

**Problem:** A shared primitive reimplemented inline at BookingBoard.tsx line 43.

**Changed file:** [BookingBoard.tsx](../../fixtures/lv-ca-bookings-ca-inline-primitive-3/BookingBoard.tsx)

```diff
--- seed/BookingBoard.tsx
+++ case/BookingBoard.tsx
@@ -40,7 +40,12 @@
   const needle = query.toLowerCase();
   const shown = bookings.filter((item) => item.guest.toLowerCase().includes(needle));
   if (bookings.length === 0) {
-    return <EmptyState title="Nothing here yet" hint="New bookings appear as they are created." />;
+    return (
+      <div className="empty">
+        <h3>Nothing here yet</h3>
+        <p>New bookings appear as they are created.</p>
+      </div>
+    );
   }
   return (
     <Panel title="Bookings">
```

### ✅ 3. lv-ca-invoices-ca-duplicate-subtree-1

**Problem:** A row subtree copied into two more components at InvoiceBoard.tsx line 33.

**Changed file:** [InvoiceBoard.tsx](../../fixtures/lv-ca-invoices-ca-duplicate-subtree-1/InvoiceBoard.tsx)

```diff
--- seed/InvoiceBoard.tsx
+++ case/InvoiceBoard.tsx
@@ -30,6 +30,26 @@
   );
 }
 
+export function ArchivedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {
+  return (
+    <li className="row">
+      <span className="row-title">{invoice.vendor}</span>
+      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>
+      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>
+    </li>
+  );
+}
+
+export function FlaggedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {
+  return (
+    <li className="row">
+      <span className="row-title">{invoice.vendor}</span>
+      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>
+      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>
+    </li>
+  );
+}
+
 interface InvoiceBoardProps {
   invoices: Invoice[];
   onOpen: (id: string) => void;
```

### ✅ 4. lv-ca-listings-ca-deep-import-2

**Problem:** A component imported from its internal file although the barrel exports it at ListingBoard.tsx line 3.

**Changed file:** [ListingBoard.tsx](../../fixtures/lv-ca-listings-ca-deep-import-2/ListingBoard.tsx)

```diff
--- seed/ListingBoard.tsx
+++ case/ListingBoard.tsx
@@ -1,6 +1,7 @@
 // Lists listings with a search box and a status badge per row.
 import { useState } from "react";
-import { Badge, Button, EmptyState, Panel, TextField } from "./ui";
+import { Badge, Button, EmptyState, Panel } from "./ui";
+import { TextField } from "./ui/controls";
 
 export type Status = "open" | "late" | "closed";
```

### ✅ 5. lv-ca-orders-ca-barrel-omits-1

**Problem:** A shared component dropped from the library barrel at ui/index.ts line 3.

**Changed file:** [ui/index.ts](../../fixtures/lv-ca-orders-ca-barrel-omits-1/ui/index.ts)

```diff
--- seed/ui/index.ts
+++ case/ui/index.ts
@@ -1,3 +1,3 @@
 export { Button, TextField } from "./controls";
 export { Badge, EmptyState, Panel } from "./display";
-export { Spinner, Tooltip } from "./feedback";
+export { Tooltip } from "./feedback";
```

### ✅ 6. lv-ca-orders-ca-inline-primitive-3

**Problem:** A shared primitive reimplemented inline at OrderBoard.tsx line 43.

**Changed file:** [OrderBoard.tsx](../../fixtures/lv-ca-orders-ca-inline-primitive-3/OrderBoard.tsx)

```diff
--- seed/OrderBoard.tsx
+++ case/OrderBoard.tsx
@@ -40,7 +40,12 @@
   const needle = query.toLowerCase();
   const shown = orders.filter((item) => item.customer.toLowerCase().includes(needle));
   if (orders.length === 0) {
-    return <EmptyState title="Nothing here yet" hint="New orders appear as they are created." />;
+    return (
+      <div className="empty">
+        <h3>Nothing here yet</h3>
+        <p>New orders appear as they are created.</p>
+      </div>
+    );
   }
   return (
     <Panel title="Orders">
```

### ✅ 7. lv-ca-patients-ca-duplicate-subtree-1

**Problem:** A row subtree copied into two more components at PatientBoard.tsx line 33.

**Changed file:** [PatientBoard.tsx](../../fixtures/lv-ca-patients-ca-duplicate-subtree-1/PatientBoard.tsx)

```diff
--- seed/PatientBoard.tsx
+++ case/PatientBoard.tsx
@@ -30,6 +30,26 @@
   );
 }
 
+export function ArchivedPatientRow({ patient, onOpen }: PatientRowProps) {
+  return (
+    <li className="row">
+      <span className="row-title">{patient.name}</span>
+      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>
+      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>
+    </li>
+  );
+}
+
+export function FlaggedPatientRow({ patient, onOpen }: PatientRowProps) {
+  return (
+    <li className="row">
+      <span className="row-title">{patient.name}</span>
+      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>
+      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>
+    </li>
+  );
+}
+
 interface PatientBoardProps {
   patients: Patient[];
   onOpen: (id: string) => void;
```

### ✅ 8. lv-ca-shipments-ca-deep-import-2

**Problem:** A component imported from its internal file although the barrel exports it at ShipmentBoard.tsx line 3.

**Changed file:** [ShipmentBoard.tsx](../../fixtures/lv-ca-shipments-ca-deep-import-2/ShipmentBoard.tsx)

```diff
--- seed/ShipmentBoard.tsx
+++ case/ShipmentBoard.tsx
@@ -1,6 +1,7 @@
 // Lists shipments with a search box and a status badge per row.
 import { useState } from "react";
-import { Badge, Button, EmptyState, Panel, TextField } from "./ui";
+import { Badge, Button, EmptyState, Panel } from "./ui";
+import { TextField } from "./ui/controls";
 
 export type Status = "open" | "late" | "closed";
```

### ✅ 9. lv-ca-tasks-ca-barrel-omits-1

**Problem:** A shared component dropped from the library barrel at ui/index.ts line 3.

**Changed file:** [ui/index.ts](../../fixtures/lv-ca-tasks-ca-barrel-omits-1/ui/index.ts)

```diff
--- seed/ui/index.ts
+++ case/ui/index.ts
@@ -1,3 +1,3 @@
 export { Button, TextField } from "./controls";
 export { Badge, EmptyState, Panel } from "./display";
-export { Spinner, Tooltip } from "./feedback";
+export { Tooltip } from "./feedback";
```

### ✅ 10. lv-ca-tasks-ca-inline-primitive-3

**Problem:** A shared primitive reimplemented inline at TaskBoard.tsx line 43.

**Changed file:** [TaskBoard.tsx](../../fixtures/lv-ca-tasks-ca-inline-primitive-3/TaskBoard.tsx)

```diff
--- seed/TaskBoard.tsx
+++ case/TaskBoard.tsx
@@ -40,7 +40,12 @@
   const needle = query.toLowerCase();
   const shown = tasks.filter((item) => item.summary.toLowerCase().includes(needle));
   if (tasks.length === 0) {
-    return <EmptyState title="Nothing here yet" hint="New tasks appear as they are created." />;
+    return (
+      <div className="empty">
+        <h3>Nothing here yet</h3>
+        <p>New tasks appear as they are created.</p>
+      </div>
+    );
   }
   return (
     <Panel title="Tasks">
```
