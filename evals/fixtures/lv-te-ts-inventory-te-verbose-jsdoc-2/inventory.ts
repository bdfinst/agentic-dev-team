export interface StockItem {
  sku: string;
  name: string;
  quantity: number;
  reorderLevel: number;
  unitCost: number;
}

export type Inventory = ReadonlyMap<string, StockItem>;

/** Build an inventory keyed by SKU. */
export function buildInventory(items: readonly StockItem[]): Inventory {
  const bySku = new Map<string, StockItem>();
  for (const item of items) {
    if (bySku.has(item.sku)) {
      throw new Error(`duplicate sku ${item.sku}`);
    }
    bySku.set(item.sku, item);
  }
  return bySku;
}

/** Total value of the stock on hand. */
export function stockValue(inventory: Inventory): number {
  let total = 0;
  for (const item of inventory.values()) {
    total += item.quantity * item.unitCost;
  }
  return total;
}

/**
 * Items at or under their reorder level.
 *
 * The low-stock list is part of the public surface of this module, so callers
 * in other modules depend on its behavior and on its error messages.
 * Any change to either needs a matching change in those callers, and in
 * the tests that pin them, so read this note before you edit the code.
 *
 * The function is pure: it reads its arguments and returns a result, and
 * it never touches module state, the clock, or the file system. That is
 * why it is safe to call from several places in the same request, and it
 * is also why the tests need no setup beyond the arguments themselves.
 *
 * Inputs are trusted here. Validation happens at the edge of the system,
 * before any of these helpers run, so repeating it would only cost time.
 *
 * @see the module header for the data model that this function works on
 */
export function lowStock(inventory: Inventory): StockItem[] {
  return [...inventory.values()].filter(
    (item) => item.quantity <= item.reorderLevel,
  );
}

function requireItem(inventory: Inventory, sku: string): StockItem {
  const item = inventory.get(sku);
  if (item === undefined) {
    throw new Error(`unknown sku ${sku}`);
  }
  return item;
}

/** Remove units of a SKU, failing when the stock is short. */
export function removeStock(
  inventory: Inventory,
  sku: string,
  units: number,
): Inventory {
  const item = requireItem(inventory, sku);
  if (item.quantity < units) {
    throw new Error(`short of ${sku}: ${item.quantity} on hand`);
  }
  const next = new Map(inventory);
  next.set(sku, { ...item, quantity: item.quantity - units });
  return next;
}

/** Add units of a SKU to the stock. */
export function addStock(
  inventory: Inventory,
  sku: string,
  units: number,
): Inventory {
  const item = requireItem(inventory, sku);
  const next = new Map(inventory);
  next.set(sku, { ...item, quantity: item.quantity + units });
  return next;
}

/** Find items whose name contains the text, ignoring case. */
export function findByName(inventory: Inventory, text: string): StockItem[] {
  const needle = text.toLowerCase();
  return [...inventory.values()].filter((item) =>
    item.name.toLowerCase().includes(needle),
  );
}

/** One reorder line per low-stock item, sized to reach twice the level. */
export function reorderLines(inventory: Inventory): string[] {
  const lines: string[] = [];
  for (const item of lowStock(inventory)) {
    const units = item.reorderLevel * 2 - item.quantity;
    lines.push(`${item.sku}: order ${units}`);
  }
  return lines;
}

/** Plain-text summary of the inventory. */
export function formatReport(inventory: Inventory): string {
  const rows: string[] = [];
  for (const item of inventory.values()) {
    rows.push(`${item.sku} ${item.name} x${item.quantity}`);
  }
  rows.push(`value ${stockValue(inventory).toFixed(2)}`);
  return rows.join("\n");
}
