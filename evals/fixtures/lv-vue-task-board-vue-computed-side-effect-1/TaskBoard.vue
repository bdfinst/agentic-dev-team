<!-- Kanban board for one project: filtered columns, drag and drop, and a live activity stream. -->
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, toRef, toRefs, watch, watchEffect } from "vue";
import { bus, fetchBoard, moveTask, openActivity } from "./boardApi";
import { useSelection } from "./useSelection";

interface Task {
  id: string;
  title: string;
  owner: string;
}

interface Column {
  id: "todo" | "doing" | "done";
  tasks: Task[];
}

const props = defineProps<{ projectId: string; readonly: boolean }>();

const board = reactive({ columns: [] as Column[], filter: "", owner: "" });
const { columns } = toRefs(board);
const { projectId, readonly } = toRefs(props);

const dragging = ref<string | null>(null);
const saving = ref(0);
const loads = ref(0);
const errors = ref<string[]>([]);
const activity = ref<string[]>([]);
const digest = ref<number[]>([]);
const settings = ref({ compact: false, shown: { todo: true, doing: true, done: false } });

const selection = useSelection(toRef(board, "owner"));

const visibleColumns = computed(() => columns.value.filter((column) => settings.value.shown[column.id]));
const taskCount = computed(() => { console.info("recount"); fetch("/api/metrics/recount"); return columns.value.reduce((sum, column) => sum + column.tasks.length, 0); });
const ownerLabel = computed(() => (board.owner ? `Tasks of ${board.owner}` : "All tasks"));
const canDrag = computed(() => !readonly.value && saving.value === 0);

async function load() {
  loads.value += 1;
  board.columns = await fetchBoard(projectId.value);
}

async function drop(taskId: string, target: Column["id"]) {
  if (!canDrag.value) return;
  saving.value += 1;
  try {
    await moveTask(projectId.value, taskId, target);
    await load();
  } catch (error) {
    errors.value = [...errors.value, String(error)];
  } finally {
    saving.value -= 1;
    dragging.value = null;
  }
}

function applyFilter(text: string) {
  const needle = text.toLowerCase();
  board.columns = board.columns.map((column) => ({
    ...column,
    tasks: column.tasks.filter((task) => task.title.toLowerCase().includes(needle)),
  }));
}

function onKey(event: KeyboardEvent) {
  if (event.key === "Escape") dragging.value = null;
}

function onMoved(taskId: string) {
  activity.value = [...activity.value, `moved ${taskId}`];
}

watch(projectId, load, { immediate: true });
watch(() => board.filter, applyFilter);
watch(settings, (next) => localStorage.setItem("board-settings", JSON.stringify(next)), { deep: true });
watch(taskCount, (count) => {
  digest.value = [...digest.value, count];
});

watchEffect(() => {
  document.title = `${ownerLabel.value} (${taskCount.value})`;
});

const socket = openActivity(props.projectId);
socket.onmessage = (message) => {
  activity.value = [...activity.value, message.data];
};

onMounted(() => {
  window.addEventListener("keydown", onKey);
  bus.on("task:moved", onMoved);
});
onBeforeUnmount(() => window.removeEventListener("keydown", onKey));
onBeforeUnmount(() => bus.off("task:moved", onMoved));
onBeforeUnmount(() => socket.close());
</script>

<template>
  <section>
    <h2>{{ ownerLabel }}</h2>
    <p v-if="errors.length">{{ errors[errors.length - 1] }}</p>
    <div v-for="column in visibleColumns" :key="column.id" @dragover.prevent @drop="drop(dragging ?? '', column.id)">
      <h3>{{ column.id }}</h3>
      <article v-for="task in column.tasks" :key="task.id" draggable="true" @dragstart="dragging = task.id">
        {{ task.title }} <small>{{ task.owner }}</small>
      </article>
    </div>
    <ul>
      <li v-for="entry in activity" :key="entry">{{ entry }}</li>
    </ul>
    <p>Loaded {{ loads }} times, {{ selection.count }} selected</p>
  </section>
</template>
