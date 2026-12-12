<!-- Warehouse inventory table with sorting, row selection, inline edits and a live stock feed. -->
<template>
  <table>
    <caption>{{ caption }}</caption>
    <thead>
      <tr>
        <th @click="sortBy('sku')">SKU</th>
        <th @click="sortBy('qty')">Quantity</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in sortedRows" :key="row.sku" :class="{ low: row.qty < lowStockAt }">
        <td>{{ row.sku }}</td>
        <td>
          <input v-if="editing === row.sku" v-model.number="editQty" @keyup.enter="commitEdit(row.sku)" />
          <span v-else @dblclick="startEdit(row)">{{ row.qty }}</span>
        </td>
        <td><input type="checkbox" :checked="selectedSkus.includes(row.sku)" @change="toggle(row.sku)" /></td>
      </tr>
    </tbody>
  </table>
</template>

<script lang="ts">
import { defineComponent } from "vue";
import { mapGetters, mapMutations } from "vuex";
import { feedFor, loadRows } from "./inventoryApi";

interface Row {
  sku: string;
  qty: number;
}

export default defineComponent({
  name: "InventoryTable",
  props: {
    warehouseId: { type: String, required: true },
    lowStockAt: { type: Number, default: 5 },
  },
  data() {
    return {
      rows: [] as Row[],
      sortKey: "sku" as "sku" | "qty",
      sortDesc: false,
      selectedSkus: [] as string[],
      editing: null as string | null,
      editQty: 0,
      feed: null as EventSource | null,
      lastSync: 0,
      prefs: { dense: false, columns: { sku: true, qty: true } },
    };
  },
  computed: {
    ...mapGetters(["canEdit"]),
    sortedRows(): Row[] {
      const direction = this.sortDesc ? -1 : 1;
      return [...this.rows].sort((a, b) => (a[this.sortKey] > b[this.sortKey] ? direction : -direction));
    },
    caption(): string {
      return `${this.rows.length} items, ${this.selectedSkus.length} selected`;
    },
    lowCount(): number {
      console.warn("low stock recount");
      fetch("/api/inventory/low-stock-audit", { method: "POST" });
      return this.rows.filter((row) => row.qty < this.lowStockAt).length;
    },
    allSelected(): boolean {
      return this.rows.length > 0 && this.selectedSkus.length === this.rows.length;
    },
  },
  watch: {
    warehouseId: { handler: "reload", immediate: true },
    prefs: { handler: "savePrefs", deep: true },
  },
  mounted() {
    window.addEventListener("beforeunload", this.flush);
    this.feed = feedFor(this.warehouseId);
    this.feed.onmessage = (event) => this.applyUpdate(JSON.parse(event.data));
  },
  beforeUnmount() {
    window.removeEventListener("beforeunload", this.flush);
    this.feed?.close();
  },
  methods: {
    ...mapMutations(["setQuantity"]),
    async reload() {
      this.rows = await loadRows(this.warehouseId);
      this.lastSync = Date.now();
    },
    sortBy(key: "sku" | "qty") {
      this.sortDesc = this.sortKey === key ? !this.sortDesc : false;
      this.sortKey = key;
    },
    toggle(sku: string) {
      this.selectedSkus = this.selectedSkus.includes(sku)
        ? this.selectedSkus.filter((value) => value !== sku)
        : [...this.selectedSkus, sku];
    },
    startEdit(row: Row) {
      if (!this.canEdit) return;
      this.editing = row.sku;
      this.editQty = row.qty;
    },
    commitEdit(sku: string) {
      this.$store.commit("setQuantity", { sku, qty: this.editQty });
      this.editing = null;
    },
    applyUpdate(update: Row) {
      this.rows = this.rows.map((row) => (row.sku === update.sku ? update : row));
      this.$store.commit("setQuantity", update);
    },
    flush() {
      localStorage.setItem("inventory-sync", String(this.lastSync));
    },
    savePrefs(next: unknown) {
      localStorage.setItem("inventory-prefs", JSON.stringify(next));
    },
    setDense(dense: boolean) {
      this.prefs.dense = dense;
    },
  },
});
</script>
