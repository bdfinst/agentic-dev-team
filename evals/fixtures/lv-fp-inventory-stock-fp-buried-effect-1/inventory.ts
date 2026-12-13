// Stock bookkeeping for a warehouse: pure helpers that return new values.

export interface StockItem {
  sku: string;
  name: string;
  onHand: number;
  reorderAt: number;
}

export interface Reservation {
  sku: string;
  quantity: number;
}

const DEFAULT_ZONES: string[] = ["receiving", "bulk", "pick-face"];

export function addItem(items: StockItem[], item: StockItem): StockItem[] {
  return [...items, item];
}

export function sortBySku(items: StockItem[]): StockItem[] {
  return [...items].sort((a, b) => a.sku.localeCompare(b.sku));
}

export function newestFirst(receipts: string[]): string[] {
  return [...receipts].reverse();
}

export function removeAt(items: StockItem[], index: number): StockItem[] {
  return [...items.slice(0, index), ...items.slice(index + 1)];
}

export function takeNext(queue: Reservation[]): { next: Reservation | undefined; rest: Reservation[] } {
  const [next, ...rest] = queue;
  return { next, rest };
}

export function renameItem(item: StockItem, name: string): StockItem {
  return { ...item, name };
}

export function withoutField(record: Record<string, number>, field: string): Record<string, number> {
  const { [field]: _dropped, ...rest } = record;
  return rest;
}

export function applyCounts(base: Record<string, number>, counts: Record<string, number>): Record<string, number> {
  return { ...base, ...counts };
}

export function zonesWith(extra: string[]): string[] {
  return [...DEFAULT_ZONES, ...extra];
}

export function needsReorder(item: StockItem): boolean {
  console.log("reorder check", item.sku);
  return item.onHand <= item.reorderAt;
}

export function lowStock(items: StockItem[]): StockItem[] {
  return items.filter(needsReorder);
}

export function toLabel(item: StockItem): string {
  return `${item.sku}: ${item.name}`;
}

export function labels(items: StockItem[]): string[] {
  return items.map(toLabel);
}

export function totalOnHand(items: StockItem[]): number {
  const total = items.reduce((sum, item) => sum + item.onHand, 0);
  return total;
}

export function isStale(countedAt: number, now: number): boolean {
  return now - countedAt > 7 * 24 * 60 * 60 * 1000;
}

export function roundUnits(value: number): number {
  const floored = Math.max(0, value);
  return Math.round(floored * 100) / 100;
}
