# Batch-2 label check: react, vue and angular reactivity

Each case is a clean file with one problem added on purpose. You are checking that **the added problem is a real problem**. You are not grading a reviewer, because no review has run yet. How to mark a case is in [batch1.md](batch1.md#how-to-mark-a-case).

Each lens has 10 cases, a deterministic sample: its finding cases sorted by name, then every Nth from the (N/2 + 1)th, where N is the case count divided by 10, rounded down. Claude put a suggested mark in every heading.

## Result

Pending review. A lens passes when at least 9 of its 10 cases are ✅.


## react-reactivity-review

- ✅ when the hook or component now breaks a rule the react-reactivity-review contract names (dependency array, setState in render, missing cleanup, unstable reference), and the file alone shows it.
- ❌ when the hook still behaves correctly for every input, or nothing in the file shows the dependency, cleanup or reference was needed.

Sample of 117 finding cases, every 11th from the 6th.

### ✅ 1. lv-react-auth-provider-react-missing-cleanup-3

**Problem:** Timer, listener or subscription opened in an effect and never released at AuthProvider.tsx line 88.

**Changed file:** [AuthProvider.tsx](../../fixtures/lv-react-auth-provider-react-missing-cleanup-3/AuthProvider.tsx#L85)

```diff
--- seed/AuthProvider.tsx
+++ case/AuthProvider.tsx
@@ -85,7 +85,6 @@
       const idleMs = Date.now() - lastRefresh.current;
       if (idleMs > 8 * 3600 * 1000) signOut();
     }, 60000);
-    return () => clearInterval(id);
   }, [session, signOut]);
 
   useEffect(() => {
```

### ✅ 2. lv-react-chat-room-react-effect-self-write-1

**Problem:** UseEffect writes a state variable that is in its own dependency array at ChatRoom.tsx line 99.

**Changed file:** [ChatRoom.tsx](../../fixtures/lv-react-chat-room-react-effect-self-write-1/ChatRoom.tsx#L96)

```diff
--- seed/ChatRoom.tsx
+++ case/ChatRoom.tsx
@@ -96,7 +96,7 @@
 
   useEffect(() => {
     setReadCounts((counts) => ({ ...counts, [roomId]: messages.length }));
-  }, [roomId, messages]);
+  }, [roomId, messages, readCounts]);
 
   const trimmed = messages.length > 200 ? messages.slice(-200) : messages;
   const handleSend = useCallback(
```

### ✅ 3. lv-react-chat-room-react-whole-object-dep-1

**Problem:** Dependency array holds a whole object when the hook reads one field at ChatRoom.tsx line 91.

**Changed file:** [ChatRoom.tsx](../../fixtures/lv-react-chat-room-react-whole-object-dep-1/ChatRoom.tsx#L88)

```diff
--- seed/ChatRoom.tsx
+++ case/ChatRoom.tsx
@@ -88,7 +88,7 @@
 
   useEffect(() => {
     document.title = `${user.name} in ${roomId}`;
-  }, [user.name, roomId]);
+  }, [user, roomId]);
 
   useEffect(() => {
     fetch(`/api/rooms/${roomId}/presence/${user.id}`, { method: "PUT" });
```

### ✅ 4. lv-react-checkout-wizard-react-missing-dep-1

**Problem:** UseEffect reads a value its dependency array leaves out at CheckoutWizard.tsx line 85.

**Changed file:** [CheckoutWizard.tsx](../../fixtures/lv-react-checkout-wizard-react-missing-dep-1/CheckoutWizard.tsx#L82)

```diff
--- seed/CheckoutWizard.tsx
+++ case/CheckoutWizard.tsx
@@ -82,7 +82,7 @@
 
   useEffect(() => {
     if (idleSeconds > 600) onCancel();
-  }, [idleSeconds, onCancel]);
+  }, [idleSeconds]);
 
   useEffect(() => {
     setSuggestions((current) => current.filter((s) => s.startsWith(address.line1.slice(0, 1))));
```

### ✅ 5. lv-react-live-metrics-react-empty-deps-1

**Problem:** Dependency array emptied although the hook reads props or state at MetricsPanel.tsx line 61.

**Changed file:** [MetricsPanel.tsx](../../fixtures/lv-react-live-metrics-react-empty-deps-1/MetricsPanel.tsx#L58)

```diff
--- seed/MetricsPanel.tsx
+++ case/MetricsPanel.tsx
@@ -58,7 +58,7 @@
       cancelled = true;
       clearInterval(timer);
     };
-  }, [endpoint, refreshMs]);
+  }, []);
 
   useEffect(() => {
     const tick = setInterval(() => {
```

### ✅ 6. lv-react-map-markers-react-callback-unmemoized-1

**Problem:** Callback passed to a memoized child is recreated on every render at MapMarkers.tsx line 100.

**Changed file:** [MapMarkers.tsx](../../fixtures/lv-react-map-markers-react-callback-unmemoized-1/MapMarkers.tsx#L97)

```diff
--- seed/MapMarkers.tsx
+++ case/MapMarkers.tsx
@@ -97,13 +97,10 @@
     );
   }, [markers, driver]);
   const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]);
-  const handleClick = useCallback(
-    (marker: Marker) => {
-      setPinned((ids) => [...ids, marker.id]);
-      onMarkerClick(marker);
-    },
-    [onMarkerClick],
-  );
+  const handleClick = (marker: Marker) => {
+    setPinned((ids) => [...ids, marker.id]);
+    onMarkerClick(marker);
+  };
 
   return (
     <div ref={containerRef}>
```

### ✅ 7. lv-react-map-markers-react-setstate-in-render-1

**Problem:** State set directly in the component body, during render at MapMarkers.tsx line 100.

**Changed file:** [MapMarkers.tsx](../../fixtures/lv-react-map-markers-react-setstate-in-render-1/MapMarkers.tsx#L97)

```diff
--- seed/MapMarkers.tsx
+++ case/MapMarkers.tsx
@@ -97,6 +97,7 @@
     );
   }, [markers, driver]);
   const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]);
+  if (pinned.length > markers.length) setPinned([]);
   const handleClick = useCallback(
     (marker: Marker) => {
       setPinned((ids) => [...ids, marker.id]);
```

### ✅ 8. lv-react-notifications-react-missing-cleanup-3

**Problem:** Timer, listener or subscription opened in an effect and never released at NotificationCenter.tsx line 58.

**Changed file:** [NotificationCenter.tsx](../../fixtures/lv-react-notifications-react-missing-cleanup-3/NotificationCenter.tsx#L55)

```diff
--- seed/NotificationCenter.tsx
+++ case/NotificationCenter.tsx
@@ -55,7 +55,7 @@
   useEffect(() => {
     const onChange = () => setVisible(!document.hidden);
     document.addEventListener("visibilitychange", onChange);
-    return () => document.removeEventListener("visibilitychange", onChange);
+    
   }, []);
 
   useEffect(() => {
```

### ✅ 9. lv-react-search-results-react-missing-cleanup-1

**Problem:** Timer, listener or subscription opened in an effect and never released at SearchResults.tsx line 61.

**Changed file:** [SearchResults.tsx](../../fixtures/lv-react-search-results-react-missing-cleanup-1/SearchResults.tsx#L58)

```diff
--- seed/SearchResults.tsx
+++ case/SearchResults.tsx
@@ -58,7 +58,7 @@
 
   useEffect(() => {
     const timer = setTimeout(() => setDebounced(query), 250);
-    return () => clearTimeout(timer);
+    
   }, [query]);
 
   useEffect(() => {
```

### ✅ 10. lv-react-video-player-react-context-unstable-1

**Problem:** Context provider value is a new object on every render at VideoPlayer.tsx line 97.

**Changed file:** [VideoPlayer.tsx](../../fixtures/lv-react-video-player-react-context-unstable-1/VideoPlayer.tsx#L94)

```diff
--- seed/VideoPlayer.tsx
+++ case/VideoPlayer.tsx
@@ -94,7 +94,7 @@
   const handleSeek = useCallback((to: number) => {
     if (videoRef.current) videoRef.current.currentTime = to;
   }, []);
-  const playback = useMemo(() => ({ position, playing }), [position, playing]);
+  const playback = { position, playing };
 
   return (
     <PlaybackContext.Provider value={playback}>
```


## vue-reactivity-review

- ✅ when the component or composable now loses reactivity, leaks a watcher or listener, or writes state where the vue-reactivity-review contract names it, and the file alone shows it.
- ❌ when the ref or reactive object is still tracked correctly, or the changed code is not one the contract names.

Sample of 123 finding cases, every 12th from the 7th.

### ✅ 1. lv-vue-alerts-panel-vue-listener-leak-1

**Problem:** Listener added in onMounted is never removed in onUnmounted at AlertsPanel.vue line 84.

**Changed file:** [AlertsPanel.vue](../../fixtures/lv-vue-alerts-panel-vue-listener-leak-1/AlertsPanel.vue#L81)

```diff
--- seed/AlertsPanel.vue
+++ case/AlertsPanel.vue
@@ -81,7 +81,6 @@
   window.addEventListener("resize", onResize);
   alertBus.on("alert", onAlert);
 });
-onBeforeUnmount(() => window.removeEventListener("resize", onResize));
 onBeforeUnmount(() => alertBus.off("alert", onAlert));
 onBeforeUnmount(() => feed.close());
 </script>
```

### ✅ 2. lv-vue-cart-summary-vue-composable-plain-arg-1

**Problem:** Reactive property passed to a composable as a plain value at CartSummary.vue line 34.

**Changed file:** [CartSummary.vue](../../fixtures/lv-vue-cart-summary-vue-composable-plain-arg-1/CartSummary.vue#L31)

```diff
--- seed/CartSummary.vue
+++ case/CartSummary.vue
@@ -31,7 +31,7 @@
 const hasCoupon = computed(() => coupon.value.length > 0);
 const label = computed(() => `${itemCount.value} items, ${total.value.toFixed(2)} ${currency.value}`);
 
-const debouncedCoupon = useDebounced(toRef(state, "coupon"), 300);
+const debouncedCoupon = useDebounced(state.coupon, 300);
 
 async function refresh() {
   if (loading.value) return;
```

### ✅ 3. lv-vue-cart-summary-vue-watch-plain-source-1

**Problem:** Watch source is a plain value, so the handler never fires at CartSummary.vue line 64.

**Changed file:** [CartSummary.vue](../../fixtures/lv-vue-cart-summary-vue-watch-plain-source-1/CartSummary.vue#L61)

```diff
--- seed/CartSummary.vue
+++ case/CartSummary.vue
@@ -61,7 +61,7 @@
   refresh();
 }
 
-watch(() => props.cartId, refresh, { immediate: true });
+watch(props.cartId, refresh, { immediate: true });
 watch(debouncedCoupon, (code) => {
   status.value = code ? "checking coupon" : "ready";
 });
```

### ✅ 4. lv-vue-chat-panel-vue-watch-no-deep-1

**Problem:** Watch of a ref holding a nested object lacks deep: true at ChatPanel.vue line 64.

**Changed file:** [ChatPanel.vue](../../fixtures/lv-vue-chat-panel-vue-watch-no-deep-1/ChatPanel.vue#L61)

```diff
--- seed/ChatPanel.vue
+++ case/ChatPanel.vue
@@ -61,7 +61,7 @@
   },
   watch: {
     ticketId: { handler: "reconnect", immediate: true },
-    settings: { handler: "persistSettings", deep: true },
+    settings: { handler: "persistSettings" },
   },
   mounted() {
     window.addEventListener("focus", this.markRead);
```

### ✅ 5. lv-vue-live-prices-vue-composable-plain-arg-1

**Problem:** Reactive property passed to a composable as a plain value at useLivePrices.ts line 50.

**Changed file:** [useLivePrices.ts](../../fixtures/lv-vue-live-prices-vue-composable-plain-arg-1/useLivePrices.ts#L47)

```diff
--- seed/useLivePrices.ts
+++ case/useLivePrices.ts
@@ -47,7 +47,7 @@
 export function useWatchlist(initial: string[]) {
   const state = reactive({ symbols: initial, filter: "" });
   const { symbols, filter } = toRefs(state);
-  const throttledFilter = useThrottled(toRef(state, "filter"), 200);
+  const throttledFilter = useThrottled(state.filter, 200);
   const dirty = ref(false);
   const shown = computed(() => symbols.value.filter((symbol) => symbol.includes(throttledFilter.value)));
 
```

### ✅ 6. lv-vue-live-prices-vue-subscription-leak-1

**Problem:** Subscription opened in setup is never closed in onUnmounted at useLivePrices.ts line 40.

**Changed file:** [useLivePrices.ts](../../fixtures/lv-vue-live-prices-vue-subscription-leak-1/useLivePrices.ts#L37)

```diff
--- seed/useLivePrices.ts
+++ case/useLivePrices.ts
@@ -37,7 +37,6 @@
     const quote: Quote = JSON.parse(event.data);
     quotes[quote.symbol] = quote;
   };
-  onUnmounted(() => ticker.close());
 
   const latest = computed(() => Object.values(quotes).sort((a, b) => b.at - a.at)[0] ?? null);
   const stale = computed(() => connected.value && latest.value !== null && Date.now() - latest.value.at > 30000);
```

### ✅ 7. lv-vue-profile-editor-vue-missing-value-2

**Problem:** Ref read without .value in script code at ProfileEditor.vue line 39.

**Changed file:** [ProfileEditor.vue](../../fixtures/lv-vue-profile-editor-vue-missing-value-2/ProfileEditor.vue#L36)

```diff
--- seed/ProfileEditor.vue
+++ case/ProfileEditor.vue
@@ -36,7 +36,7 @@
   saving.value = true;
   try {
     await saveProfile(props.userId, { ...draft.value, username: username.value, bio: bio.value });
-    saveCount.value += 1;
+    saveCount += 1;
     emit("saved", draft.value);
   } finally {
     saving.value = false;
```

### ✅ 8. lv-vue-session-composables-vue-effect-self-write-1

**Problem:** WatchEffect writes a ref it also reads at useSession.ts line 125.

**Changed file:** [useSession.ts](../../fixtures/lv-vue-session-composables-vue-effect-self-write-1/useSession.ts#L122)

```diff
--- seed/useSession.ts
+++ case/useSession.ts
@@ -122,8 +122,8 @@
     if (!connected.value) return;
     events.value = [...events.value, message.data];
   };
-  watch(events, (list) => {
-    counts.value = [...counts.value, list.length];
+  watchEffect(() => {
+    counts.value = [...counts.value, events.value.length];
   });
   onUnmounted(() => feed.close());
   return { connected, events };
```

### ✅ 9. lv-vue-session-composables-vue-watch-plain-source-1

**Problem:** Watch source is a plain value, so the handler never fires at useSession.ts line 47.

**Changed file:** [useSession.ts](../../fixtures/lv-vue-session-composables-vue-watch-plain-source-1/useSession.ts#L44)

```diff
--- seed/useSession.ts
+++ case/useSession.ts
@@ -44,7 +44,7 @@
     }
   }
 
-  watch(() => filters.page, load);
+  watch(filters.page, load);
   watch(debounced, load);
   return { query, page, results, busy: computed(() => pending.value > 0) };
 }
```

### ✅ 10. lv-vue-task-board-vue-missing-value-2

**Problem:** Ref read without .value in script code at TaskBoard.vue line 40.

**Changed file:** [TaskBoard.vue](../../fixtures/lv-vue-task-board-vue-missing-value-2/TaskBoard.vue#L37)

```diff
--- seed/TaskBoard.vue
+++ case/TaskBoard.vue
@@ -37,7 +37,7 @@
 const canDrag = computed(() => !readonly.value && saving.value === 0);
 
 async function load() {
-  loads.value += 1;
+  loads += 1;
   board.columns = await fetchBoard(projectId.value);
 }
 
```


## angular-reactivity-review

- ✅ when the component now leaks a subscription, mutates OnPush or signal state in place, or leaves the zone in the way the angular-reactivity-review contract names, and the file alone shows it.
- ❌ when change detection or cleanup still works as before, or the changed code is not one the contract names.

Sample of 99 finding cases, every 9th from the 5th.

### ✅ 1. lv-ang-cart-signals-ang-effect-self-write-2

**Problem:** Effect() writes a signal it also reads at cart.component.ts line 61.

**Changed file:** [cart.component.ts](../../fixtures/lv-ang-cart-signals-ang-effect-self-write-2/cart.component.ts#L58)

```diff
--- seed/cart.component.ts
+++ case/cart.component.ts
@@ -58,7 +58,7 @@
     effect(
       () => {
         this.items();
-        this.viewed.update((n) => n + 1);
+        this.viewed.set(this.viewed() + 1);
       },
       { allowSignalWrites: true },
     );
```

### ✅ 2. lv-ang-cart-signals-ang-subscription-leak-1

**Problem:** Subscription is never ended when the component is destroyed at cart.component.ts line 68.

**Changed file:** [cart.component.ts](../../fixtures/lv-ang-cart-signals-ang-subscription-leak-1/cart.component.ts#L65)

```diff
--- seed/cart.component.ts
+++ case/cart.component.ts
@@ -65,7 +65,7 @@
     effect(() => {
       document.title = this.label();
     });
-    this.cartService.stock$.pipe(takeUntilDestroyed()).subscribe((count) => this.lowStock.set(count));
+    this.cartService.stock$.subscribe((count) => this.lowStock.set(count));
     this.cartService.coupons$.pipe(takeUntilDestroyed()).subscribe((code) => this.coupon.set(code));
   }
 
```

### ✅ 3. lv-ang-chart-widget-ang-subscription-leak-4

**Problem:** Subscription is never ended when the component is destroyed at chart-widget.component.ts line 57.

**Changed file:** [chart-widget.component.ts](../../fixtures/lv-ang-chart-widget-ang-subscription-leak-4/chart-widget.component.ts#L54)

```diff
--- seed/chart-widget.component.ts
+++ case/chart-widget.component.ts
@@ -54,7 +54,7 @@
       .subscribe((window) => {
         this.rangeLabel = `${window.from} to ${window.to}`;
       });
-    this.metrics.alerts$.pipe(takeUntil(this.destroy$)).subscribe((count) => {
+    this.metrics.alerts$.subscribe((count) => {
       this.alertCount = count;
     });
     this.annotationSub = this.metrics.annotations$.subscribe((note) => {
```

### ✅ 4. lv-ang-fleet-map-ang-subscription-leak-3

**Problem:** Subscription is never ended when the component is destroyed at fleet-map.component.ts line 49.

**Changed file:** [fleet-map.component.ts](../../fixtures/lv-ang-fleet-map-ang-subscription-leak-3/fleet-map.component.ts#L46)

```diff
--- seed/fleet-map.component.ts
+++ case/fleet-map.component.ts
@@ -46,7 +46,6 @@
     this.fleet.selection$
       .pipe(
         switchMap((id) => this.fleet.details(id)),
-        takeUntil(this.destroy$),
       )
       .subscribe((details) => {
         this.details = details;
```

### ✅ 5. lv-ang-live-feed-ang-nested-subscribe-1

**Problem:** Subscribe inside a subscribe callback instead of switchMap at live-feed.component.ts line 44.

**Changed file:** [live-feed.component.ts](../../fixtures/lv-ang-live-feed-ang-nested-subscribe-1/live-feed.component.ts#L41)

```diff
--- seed/live-feed.component.ts
+++ case/live-feed.component.ts
@@ -41,14 +41,9 @@
     this.feed.typing$.pipe(takeUntil(this.destroy$)).subscribe((count) => {
       this.typing = count;
     });
-    this.feed.replies$
-      .pipe(
-        concatMap((id) => this.feed.thread(id)),
-        takeUntil(this.destroy$),
-      )
-      .subscribe((thread) => {
-        this.events = [...this.events, ...thread];
-      });
+    this.feed.replies$.pipe(takeUntil(this.destroy$)).subscribe((id) => {
+      this.feed.thread(id).subscribe((thread) => { this.events = [...this.events, ...thread]; });
+    });
     this.presenceSub = this.feed.presence$.subscribe(() => {
       this.idleSeconds = 0;
     });
```

### ✅ 6. lv-ang-order-board-ang-expression-changed-1

**Problem:** Bound state set in ngAfterViewInit at order-board.component.ts line 82.

**Changed file:** [order-board.component.ts](../../fixtures/lv-ang-order-board-ang-expression-changed-1/order-board.component.ts#L79)

```diff
--- seed/order-board.component.ts
+++ case/order-board.component.ts
@@ -79,6 +79,7 @@
 
   ngAfterViewInit(): void {
     this.host.nativeElement.scrollTop = 0;
+    this.visibleCount = this.orders.length;
   }
 
   select(id: string): void {
```

### ✅ 7. lv-ang-order-board-ang-subscription-leak-2

**Problem:** Subscription is never ended when the component is destroyed at order-board.component.ts line 51.

**Changed file:** [order-board.component.ts](../../fixtures/lv-ang-order-board-ang-subscription-leak-2/order-board.component.ts#L48)

```diff
--- seed/order-board.component.ts
+++ case/order-board.component.ts
@@ -48,7 +48,7 @@
       this.orders = orders;
       this.cdr.markForCheck();
     });
-    this.orderService.stock$.pipe(takeUntil(this.destroy$)).subscribe((low) => {
+    this.orderService.stock$.subscribe((low) => {
       this.lowStock = low;
       this.cdr.markForCheck();
     });
```

### ✅ 8. lv-ang-profile-form-ang-subscription-leak-1

**Problem:** Subscription is never ended when the component is destroyed at profile-form.component.ts line 55.

**Changed file:** [profile-form.component.ts](../../fixtures/lv-ang-profile-form-ang-subscription-leak-1/profile-form.component.ts#L52)

```diff
--- seed/profile-form.component.ts
+++ case/profile-form.component.ts
@@ -52,7 +52,7 @@
         this.usernameTaken = taken;
         this.cdr.markForCheck();
       });
-    this.form.statusChanges.pipe(takeUntil(this.destroy$)).subscribe(() => {
+    this.form.statusChanges.subscribe(() => {
       this.completion = Math.round((Object.values(this.form.value).filter(Boolean).length / 3) * 100);
       this.cdr.markForCheck();
     });
```

### ✅ 9. lv-ang-stock-signals-ang-expression-changed-1

**Problem:** Bound state set in ngAfterViewInit at stock-panel.component.ts line 80.

**Changed file:** [stock-panel.component.ts](../../fixtures/lv-ang-stock-signals-ang-expression-changed-1/stock-panel.component.ts#L77)

```diff
--- seed/stock-panel.component.ts
+++ case/stock-panel.component.ts
@@ -77,6 +77,7 @@
 
   ngAfterViewInit(): void {
     this.lastSync = new Date(0).toISOString();
+    this.visible = this.products().length;
   }
 
   receive(sku: string, quantity: number): void {
```

### ✅ 10. lv-ang-stock-signals-ang-subscription-leak-1

**Problem:** Subscription is never ended when the component is destroyed at stock-panel.component.ts line 70.

**Changed file:** [stock-panel.component.ts](../../fixtures/lv-ang-stock-signals-ang-subscription-leak-1/stock-panel.component.ts#L67)

```diff
--- seed/stock-panel.component.ts
+++ case/stock-panel.component.ts
@@ -67,7 +67,7 @@
       },
       { allowSignalWrites: true },
     );
-    this.stock.products$.pipe(takeUntilDestroyed()).subscribe((products) => this.products.set(products));
+    this.stock.products$.subscribe((products) => this.products.set(products));
     this.stock.thresholds$.pipe(takeUntilDestroyed()).subscribe((value) => this.threshold.set(value));
     this.feedSub = this.stock.feed$.subscribe((note) => {
       this.notes = [...this.notes, note];
```
