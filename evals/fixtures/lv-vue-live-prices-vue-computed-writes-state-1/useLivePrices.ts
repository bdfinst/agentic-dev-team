/** Composables that stream prices, keep a watchlist and track the market session. */
import {
  computed,
  onMounted,
  onScopeDispose,
  onUnmounted,
  reactive,
  ref,
  toRef,
  toRefs,
  watch,
  watchEffect,
  type Ref,
} from "vue";
import { openTicker, priceBus, saveWatchlist } from "./marketApi";
import { useThrottled } from "./useThrottled";

interface Quote {
  symbol: string;
  price: number;
  at: number;
}

export function useQuotes(symbols: Ref<string[]>) {
  const quotes = reactive<Record<string, Quote>>({});
  const connected = ref(false);
  const errors = ref(0);
  const ticker = openTicker(symbols.value);

  ticker.onopen = () => {
    connected.value = true;
  };
  ticker.onerror = () => {
    errors.value += 1;
  };
  ticker.onmessage = (event) => {
    const quote: Quote = JSON.parse(event.data);
    quotes[quote.symbol] = quote;
  };
  onUnmounted(() => ticker.close());

  const latest = computed(() => Object.values(quotes).sort((a, b) => b.at - a.at)[0] ?? null);
  const now = ref(Date.now());
  const clock = setInterval(() => {
    now.value = Date.now();
  }, 5000);
  onScopeDispose(() => clearInterval(clock));
  const stale = computed(() => connected.value && latest.value !== null && now.value - latest.value.at > 30000);
  return { quotes, connected, errors, latest, stale };
}

export function useWatchlist(initial: string[]) {
  const state = reactive({ symbols: initial, filter: "" });
  const { symbols, filter } = toRefs(state);
  const throttledFilter = useThrottled(toRef(state, "filter"), 200);
  const dirty = ref(false);
  const shown = computed(() => symbols.value.filter((symbol) => symbol.includes(throttledFilter.value)));

  function add(symbol: string) {
    state.symbols = [...state.symbols, symbol];
    dirty.value = true;
  }

  watch(() => state.symbols, async (next) => {
    await saveWatchlist(next);
    dirty.value = false;
  });
  return { ...toRefs(state), shown, dirty, add, filter };
}

export function useSessionClock(open: Ref<number>, close: Ref<number>) {
  const now = ref(Date.now());
  const marketOpen = computed(() => now.value >= open.value && now.value < close.value);
  const label = computed(() => { now.value = Date.now(); return marketOpen.value ? "Market open" : "Market closed"; });
  const stop = watch([open, close], () => {
    now.value = Date.now();
  });
  onScopeDispose(stop);
  const timer = setInterval(() => {
    now.value = Date.now();
  }, 1000);
  onScopeDispose(() => clearInterval(timer));
  return { now, marketOpen, label };
}

export function useAlerts(threshold: Ref<number>) {
  const settings = ref({ sound: true, thresholds: { up: 5, down: 5 } });
  const fired = ref<string[]>([]);
  const log = ref<number[]>([]);

  const onSpike = (symbol: string) => {
    fired.value = [...fired.value, symbol];
  };
  onMounted(() => priceBus.on("spike", onSpike));
  onUnmounted(() => priceBus.off("spike", onSpike));

  watch(settings, (next) => localStorage.setItem("alert-settings", JSON.stringify(next)), { deep: true });
  watch(fired, (list) => {
    log.value = [...log.value, list.length];
  });
  watchEffect(() => {
    document.title = `${fired.value.length} alerts above ${threshold.value}`;
  });
  return { settings, fired, log };
}
