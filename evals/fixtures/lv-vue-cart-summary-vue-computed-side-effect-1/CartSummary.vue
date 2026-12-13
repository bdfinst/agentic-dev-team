<!-- Shopping cart summary: line items, a debounced coupon check and live stock notices. -->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, toRef, toRefs, watch, watchEffect } from "vue";
import { analytics } from "./analytics";
import { loadCart } from "./api";
import { useDebounced } from "./useDebounced";

interface Item {
  sku: string;
  name: string;
  price: number;
  quantity: number;
}

const props = defineProps<{ cartId: string; currency: string }>();
const emit = defineEmits<{ (event: "checkout", total: number): void }>();

const state = reactive({ items: [] as Item[], coupon: "", shipping: 0 });
const { items, coupon } = toRefs(state);
const { cartId, currency } = toRefs(props);

const loading = ref(false);
const status = ref("idle");
const attempts = ref(0);
const history = ref<number[]>([]);
const notices = ref<string[]>([]);
const draft = ref({ note: "", address: { city: "", postcode: "" } });

const total = computed(() => items.value.reduce((sum, item) => sum + item.price * item.quantity, 0) + state.shipping);
const itemCount = computed(() => { analytics.track("cart-viewed"); return items.value.length; });
const hasCoupon = computed(() => coupon.value.length > 0);
const label = computed(() => `${itemCount.value} items, ${total.value.toFixed(2)} ${currency.value}`);

const debouncedCoupon = useDebounced(toRef(state, "coupon"), 300);

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  attempts.value += 1;
  try {
    state.items = await loadCart(cartId.value);
    status.value = "ready";
  } finally {
    loading.value = false;
  }
}

function persistDraft() {
  localStorage.setItem(`draft:${cartId.value}`, JSON.stringify(draft.value));
}

function setCity(city: string) {
  draft.value.address.city = city;
}

function checkout() {
  emit("checkout", total.value);
}

function syncCart() {
  refresh();
}

watch(() => props.cartId, refresh, { immediate: true });
watch(debouncedCoupon, (code) => {
  status.value = code ? "checking coupon" : "ready";
});
watch(draft, persistDraft, { deep: true });
watch(items, (list) => {
  history.value = [...history.value, list.length];
});

watchEffect(() => {
  document.title = `Cart (${itemCount.value})`;
});

const source = new EventSource(`/api/carts/${props.cartId}/stock`);
source.onmessage = (event) => {
  notices.value = [...notices.value, event.data];
};

onMounted(() => window.addEventListener("online", syncCart));
onUnmounted(() => window.removeEventListener("online", syncCart));
onUnmounted(() => source.close());
</script>

<template>
  <section>
    <h2>{{ label }}</h2>
    <p v-if="hasCoupon">Coupon {{ coupon }} ({{ status }})</p>
    <ul>
      <li v-for="item in items" :key="item.sku">{{ item.name }} x{{ item.quantity }}</li>
    </ul>
    <ul>
      <li v-for="notice in notices" :key="notice">{{ notice }}</li>
    </ul>
    <input :value="draft.address.city" @input="setCity(($event.target as HTMLInputElement).value)" />
    <button :disabled="loading" @click="checkout">Check out ({{ attempts }})</button>
  </section>
</template>
