<!-- Operations alert panel: grouped alerts, acknowledge actions and a live incident feed. -->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, toRef, toRefs, watch, watchEffect } from "vue";
import { ackAlert, alertBus, fetchAlerts, openIncidentFeed } from "./alertsApi";
import { useSelection } from "./useSelection";

interface Alert {
  id: string;
  severity: "low" | "high";
  service: string;
  acknowledged: boolean;
}

const props = defineProps<{ team: string; showAcknowledged: boolean }>();

const store = reactive({ alerts: [] as Alert[], groupBy: "service" as "service" | "severity", query: "" });
const { alerts, groupBy } = toRefs(store);
const { team, showAcknowledged } = toRefs(props);

const loading = ref(false);
const failures = ref(0);
const incidents = ref<string[]>([]);
const prefs = ref({ muted: false, groups: { service: true, severity: true } });
const seenCounts = ref<number[]>([]);

const selection = useSelection(toRef(store, "query"));

const visible = computed(() => alerts.value.filter((alert) => showAcknowledged.value || !alert.acknowledged));
const grouped = computed(() => {
  const groups: Record<string, Alert[]> = {};
  for (const alert of visible.value) {
    (groups[alert[groupBy.value]] ??= []).push(alert);
  }
  return groups;
});
const highCount = computed(() => { navigator.sendBeacon("/api/metrics/high-count"); return visible.value.filter((alert) => alert.severity === "high").length; });
const headline = computed(() => `${team.value}: ${highCount.value} high, ${visible.value.length} open`);

async function reload() {
  if (loading.value) return;
  loading.value = true;
  try {
    store.alerts = await fetchAlerts(team.value);
  } catch {
    failures.value += 1;
  } finally {
    loading.value = false;
  }
}

async function acknowledge(id: string) {
  await ackAlert(id);
  store.alerts = store.alerts.map((alert) => (alert.id === id ? { ...alert, acknowledged: true } : alert));
}

function onAlert(alert: Alert) {
  store.alerts = [alert, ...store.alerts];
}

function onResize() {
  document.body.dataset.compact = String(window.innerWidth < 800);
}

watch(team, reload, { immediate: true });
watch(() => store.query, (query) => selection.filter(query));
watch(prefs, (next) => localStorage.setItem("alert-prefs", JSON.stringify(next)), { deep: true });
watch(visible, (list) => {
  seenCounts.value = [...seenCounts.value, list.length];
});

watchEffect(() => {
  document.title = headline.value;
});

const feed = openIncidentFeed(props.team);
feed.onmessage = (event) => {
  incidents.value = [...incidents.value, event.data];
};

onMounted(() => {
  window.addEventListener("resize", onResize);
  alertBus.on("alert", onAlert);
});
onBeforeUnmount(() => window.removeEventListener("resize", onResize));
onBeforeUnmount(() => alertBus.off("alert", onAlert));
onBeforeUnmount(() => feed.close());
</script>

<template>
  <section>
    <h2>{{ headline }}</h2>
    <div v-for="(group, name) in grouped" :key="name">
      <h3>{{ name }}</h3>
      <ul>
        <li v-for="alert in group" :key="alert.id">
          {{ alert.service }} {{ alert.severity }}
          <button v-if="!alert.acknowledged" @click="acknowledge(alert.id)">Acknowledge</button>
        </li>
      </ul>
    </div>
    <p v-if="failures > 2">Alerts may be out of date</p>
    <ul>
      <li v-for="incident in incidents" :key="incident">{{ incident }}</li>
    </ul>
  </section>
</template>
