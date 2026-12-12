# Batch-2 label check: a11y-review

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet. How to mark a case is in [batch1.md](batch1.md#how-to-mark-a-case).

The 10 cases are a deterministic sample: the 126 finding cases sorted by name, then every 12th from the 7th. Claude put a suggested mark in every heading.

## Result

Pending review. A lens passes when at least 9 of its 10 cases are ✅.

## a11y-review

- ✅ when the markup now has an accessibility barrier the a11y-review contract names, and the file alone shows it.
- ❌ when assistive technology users are not affected, or nothing in the file shows the element should behave differently.

### ✅ 1. lv-a11y-article-blog-a11y-img-alt-drop-3

**Problem:** Image with no alt attribute at article.html line 42.

**Changed file:** [article.html](../../fixtures/lv-a11y-article-blog-a11y-img-alt-drop-3/article.html#L42)

```diff
--- seed/article.html
+++ case/article.html
@@ -39,7 +39,7 @@
         <h2>Harvest</h2>
         <p>Pick fruit when it is fully colored and gives slightly under a thumb.</p>
         <figure>
-          <img src="harvest.jpg" alt="Wooden bowl heaped with red cherry tomatoes" width="480" height="320" />
+          <img src="harvest.jpg" width="480" height="320" />
           <figcaption>A first harvest of cherry tomatoes.</figcaption>
         </figure>
 
```

### ✅ 2. lv-a11y-checkout-payment-a11y-input-label-drop-3

**Problem:** Form control whose label element was replaced by plain text at checkout.html line 38.

**Changed file:** [checkout.html](../../fixtures/lv-a11y-checkout-payment-a11y-input-label-drop-3/checkout.html#L38)

```diff
--- seed/checkout.html
+++ case/checkout.html
@@ -35,7 +35,7 @@
         </p>
 
         <p>
-          <label for="cardCvc">Security code (required)</label>
+          <span>Security code (required)</span>
           <input id="cardCvc" name="cardCvc" type="text" inputmode="numeric" autocomplete="cc-csc" required aria-required="true" />
         </p>
 
```

### ✅ 3. lv-a11y-confirm-dialog-a11y-modal-nontrapping-1

**Problem:** Modal dialog opened non-modally, so focus is not trapped at dialog.html line 60.

**Changed file:** [dialog.html](../../fixtures/lv-a11y-confirm-dialog-a11y-modal-nontrapping-1/dialog.html#L60)

```diff
--- seed/dialog.html
+++ case/dialog.html
@@ -57,7 +57,7 @@
       const menuBtn = document.getElementById("menuBtn");
       const moreMenu = document.getElementById("moreMenu");
 
-      renameBtn.addEventListener("click", () => renameDialog.showModal());
+      renameDialog.showModal()); => renameBtn.addEventListener("click", () => renameDialog.show()); => renameDialog.showModal());
       renameDialog.addEventListener("close", () => renameBtn.focus());
 
       deleteBtn.addEventListener("click", () => deleteDialog.showModal());
```

### ✅ 4. lv-a11y-dashboard-report-a11y-name-drop-1

**Problem:** Icon-only button with no accessible name at dashboard.html line 23.

**Changed file:** [dashboard.html](../../fixtures/lv-a11y-dashboard-report-a11y-name-drop-1/dashboard.html#L23)

```diff
--- seed/dashboard.html
+++ case/dashboard.html
@@ -20,7 +20,7 @@
 
     <main>
       <p id="refreshNote" class="muted" role="status" aria-live="polite">Updated 2 minutes ago</p>
-      <button type="button" id="refreshBtn" aria-label="Refresh figures">
+      <button type="button" id="refreshBtn">
         <svg aria-hidden="true" focusable="false" width="16" height="16" viewBox="0 0 16 16"><path d="M13 8a5 5 0 1 1-2-4" stroke="currentColor" fill="none" /></svg>
       </button>
 
```

### ✅ 5. lv-a11y-data-filters-a11y-name-drop-3

**Problem:** Icon-only button with no accessible name at report.html line 56.

**Changed file:** [report.html](../../fixtures/lv-a11y-data-filters-a11y-name-drop-3/report.html#L56)

```diff
--- seed/report.html
+++ case/report.html
@@ -53,7 +53,7 @@
             </th>
             <th scope="col">
               Total
-              <button type="button" class="sort-btn" aria-label="Sort by total">
+              <button type="button" class="sort-btn">
                 <svg aria-hidden="true" focusable="false" width="12" height="12" viewBox="0 0 12 12"><path d="M2 4l4 4 4-4" stroke="currentColor" fill="none" /></svg>
               </button>
             </th>
```

### ✅ 6. lv-a11y-product-gallery-a11y-svg-name-drop-1

**Problem:** SVG icon that carries information but has no accessible text at gallery.html line 70.

**Changed file:** [gallery.html](../../fixtures/lv-a11y-product-gallery-a11y-svg-name-drop-1/gallery.html#L70)

```diff
--- seed/gallery.html
+++ case/gallery.html
@@ -67,7 +67,7 @@
           </button>
         </p>
         <p>
-          <svg role="img" aria-label="Free shipping" width="16" height="16" viewBox="0 0 16 16"><path d="M1 8h10l3-4v8H1z" fill="currentColor" /></svg>
+          <svg role="img" width="16" height="16" viewBox="0 0 16 16"><path d="M1 8h10l3-4v8H1z" fill="currentColor" /></svg>
           Free shipping over $50
         </p>
         <p>
```

### ✅ 7. lv-a11y-settings-switches-a11y-tabindex-drop-1

**Problem:** Custom widget with no tabindex at settings.html line 22.

**Changed file:** [settings.html](../../fixtures/lv-a11y-settings-switches-a11y-tabindex-drop-1/settings.html#L22)

```diff
--- seed/settings.html
+++ case/settings.html
@@ -19,7 +19,7 @@
         <h2 id="emailHeading">Email</h2>
         <div class="row">
           <span id="digestLabel">Weekly digest</span>
-          <div id="digestSwitch" class="switch" role="switch" aria-checked="true" aria-labelledby="digestLabel" tabindex="0" onclick="toggle(this)" onkeydown="onSwitchKey(event, this)"></div>
+          <div id="digestSwitch" class="switch" role="switch" aria-checked="true" aria-labelledby="digestLabel" onclick="toggle(this)" onkeydown="onSwitchKey(event, this)"></div>
         </div>
         <div class="row">
           <span id="mentionLabel">Mentions</span>
```

### ✅ 8. lv-a11y-signup-form-a11y-outline-none-1

**Problem:** Focus outline removed with no replacement at signup.html line 9.

**Changed file:** [signup.html](../../fixtures/lv-a11y-signup-form-a11y-outline-none-1/signup.html#L9)

```diff
--- seed/signup.html
+++ case/signup.html
@@ -6,7 +6,7 @@
     <title>Create your account</title>
     <style>
       body { background: #ffffff; color: #1a1a1a; font-family: system-ui, sans-serif; }
-      :focus-visible { outline: 3px solid #005fcc; outline-offset: 2px; }
+      :focus-visible { outline: none; }
       .hint { color: #595959; }
       .error { color: #a30000; }
     </style>
```

### ✅ 9. lv-a11y-spa-router-a11y-live-drop-2

**Problem:** Live region attributes removed from a status region at app.html line 41.

**Changed file:** [app.html](../../fixtures/lv-a11y-spa-router-a11y-live-drop-2/app.html#L41)

```diff
--- seed/app.html
+++ case/app.html
@@ -38,7 +38,7 @@
     </section>
 
     <div id="announcer" class="sr-only" role="status" aria-live="polite"></div>
-    <div id="toast" class="meta" role="status" aria-live="polite"></div>
+    <div id="toast" class="meta"></div>
 
     <script>
       const titles = { inbox: "Inbox", sent: "Sent", drafts: "Drafts" };
```

### ✅ 10. lv-a11y-tabs-accordion-a11y-name-drop-1

**Problem:** Icon-only button with no accessible name at components.html line 47.

**Changed file:** [components.html](../../fixtures/lv-a11y-tabs-accordion-a11y-name-drop-1/components.html#L47)

```diff
--- seed/components.html
+++ case/components.html
@@ -44,7 +44,7 @@
       <p>
         <button type="button" class="chip" id="chipRefund">Refund policy</button>
         <button type="button" class="chip" id="chipPrivacy">Privacy policy</button>
-        <button type="button" id="closeHelp" aria-label="Close help center">
+        <button type="button" id="closeHelp">
           <svg aria-hidden="true" focusable="false" width="16" height="16" viewBox="0 0 16 16"><path d="M3 3l10 10M13 3L3 13" stroke="currentColor" fill="none" /></svg>
         </button>
         <a href="/contact" class="contact-link">Contact support</a>
```
