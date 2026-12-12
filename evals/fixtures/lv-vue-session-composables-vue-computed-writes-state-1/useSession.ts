/** Composables for a signed-in session: filters, autosave, presence and a live feed. */
import {
  computed,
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
import { bus, openFeed, savePreferences } from "./services";
import { useDebounced } from "./useDebounced";

interface User {
  name: string;
  roles: string[];
}

export function useFilters() {
  const state = reactive({ query: "", page: 1, pageSize: 20 });
  function reset() {
    state.query = "";
    state.page = 1;
  }
  return { ...toRefs(state), reset };
}

export function useSearch(fetchPage: (query: string, page: number) => Promise<string[]>) {
  const filters = reactive({ query: "", page: 1 });
  const { query, page } = toRefs(filters);
  const results = ref<string[]>([]);
  const pending = ref(0);
  const debounced = useDebounced(toRef(filters, "query"), 250);

  async function load() {
    pending.value += 1;
    try {
      results.value = await fetchPage(debounced.value, page.value);
    } finally {
      pending.value -= 1;
    }
  }

  watch(() => filters.page, load);
  watch(debounced, load);
  return { query, page, results, busy: computed(() => pending.value > 0) };
}

export function useAutosave(source: Ref<string>, save: (value: string) => void) {
  const stop = watch(source, save);
  onScopeDispose(stop);
}

export function usePreferences() {
  const preferences = ref({ theme: "light", notifications: { email: true, push: false } });
  const saved = ref(false);
  const stop = watch(
    preferences,
    async (next) => {
      await savePreferences(next);
      saved.value = true;
    },
    { deep: true },
  );
  onScopeDispose(stop);
  return { preferences, saved };
}

export function useCurrentUser(user: Ref<User>) {
  const lastChecked = ref(0);
  const initials = computed(() =>
    user.value.name
      .split(" ")
      .map((part) => part[0])
      .join(""),
  );
  const isAdmin = computed(() => user.value.roles.includes("admin"));
  const label = computed(() => { lastChecked.value = Date.now(); return `${user.value.name} (${user.value.roles.length} roles)`; });
  function touch() {
    lastChecked.value = Date.now();
  }
  return { initials, isAdmin, label, lastChecked, touch };
}

export function usePresence() {
  const online = ref(false);
  const peers = ref<string[]>([]);
  const onJoin = (name: string) => {
    peers.value = [...peers.value, name];
  };
  const onLeave = (name: string) => {
    peers.value = peers.value.filter((peer) => peer !== name);
  };
  bus.on("presence:join", onJoin);
  bus.on("presence:leave", onLeave);
  onUnmounted(() => bus.off("presence:join", onJoin));
  onUnmounted(() => bus.off("presence:leave", onLeave));
  const update = () => {
    online.value = navigator.onLine;
  };
  window.addEventListener("online", update);
  window.addEventListener("offline", update);
  onUnmounted(() => {
    window.removeEventListener("online", update);
    window.removeEventListener("offline", update);
  });
  return { online, peers };
}

export function useLiveFeed(channel: Ref<string>) {
  const connected = ref(false);
  const events = ref<string[]>([]);
  const counts = ref<number[]>([]);
  const feed = openFeed(channel.value);
  feed.onopen = () => {
    connected.value = true;
  };
  feed.onmessage = (message) => {
    if (!connected.value) return;
    events.value = [...events.value, message.data];
  };
  watch(events, (list) => {
    counts.value = [...counts.value, list.length];
  });
  onUnmounted(() => feed.close());
  return { connected, events };
}
