<!-- Profile editor: a nested draft, an avatar upload with progress and a live username check. -->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, toRef, toRefs, watch, watchEffect } from "vue";
import { checkUsername, saveProfile, uploadAvatar } from "./profileApi";
import { useDebounced } from "./useDebounced";
import { useDirtyTracking } from "./useDirtyTracking";

interface Profile {
  username: string;
  bio: string;
  social: { twitter: string; site: string };
}

const props = defineProps<{ profile: Profile; userId: string }>();
const emit = defineEmits<{ (event: "saved", profile: Profile): void }>();

const form = reactive({ ...props.profile, dirty: false });
const { username, bio } = toRefs(form);
const draft = ref<Profile>({ ...props.profile, social: { ...props.profile.social } });
const progress = ref(0);
const available = ref<boolean | null>(null);
const saving = ref(false);
const saveCount = ref(0);
const events = ref<number[]>([]);

const debouncedName = useDebounced(toRef(form, "username"), 400);
const { isDirty } = useDirtyTracking(toRef(form, "bio"));

const bioLength = computed(() => { localStorage.setItem("bio-length", String(bio.value.length)); return bio.value.length; });
const canSave = computed(() => isDirty.value && available.value !== false && !saving.value);
const preview = computed(() => `${username.value}: ${bio.value.slice(0, 80)}`);
const socialCount = computed(() => Object.values(draft.value.social).filter(Boolean).length);

async function save() {
  if (saving.value) return;
  saving.value = true;
  try {
    await saveProfile(props.userId, { ...draft.value, username: username.value, bio: bio.value });
    saveCount.value += 1;
    emit("saved", draft.value);
  } finally {
    saving.value = false;
  }
}

async function upload(file: File) {
  progress.value = 0;
  await uploadAvatar(props.userId, file, (fraction) => {
    progress.value = Math.round(fraction * 100);
  });
}

function warnUnsaved(event: BeforeUnloadEvent) {
  if (isDirty.value) event.preventDefault();
}

watch(debouncedName, async (name) => {
  available.value = name === props.profile.username ? true : await checkUsername(name);
});
watch(() => props.userId, () => {
  available.value = null;
});
watch(draft, (next) => localStorage.setItem(`draft:${props.userId}`, JSON.stringify(next)), { deep: true });
watch(saveCount, (count) => {
  events.value = [...events.value, count];
});

watchEffect(() => {
  document.title = saving.value ? "Saving profile..." : "Edit profile";
});

const channel = new BroadcastChannel(`profile:${props.userId}`);
channel.onmessage = () => {
  available.value = null;
};

onMounted(() => window.addEventListener("beforeunload", warnUnsaved));
onUnmounted(() => window.removeEventListener("beforeunload", warnUnsaved));
onUnmounted(() => channel.close());
</script>

<template>
  <form @submit.prevent="save">
    <input v-model="form.username" aria-label="Username" />
    <small v-if="available === false">Name taken</small>
    <textarea v-model="form.bio" aria-label="Bio" />
    <small>{{ bioLength }}/280, {{ socialCount }} links</small>
    <input v-model="draft.social.site" aria-label="Website" />
    <input type="file" @change="upload(($event.target as HTMLInputElement).files![0])" />
    <progress v-if="progress > 0 && progress < 100" :value="progress" max="100" />
    <p>{{ preview }}</p>
    <button :disabled="!canSave">Save</button>
  </form>
</template>
