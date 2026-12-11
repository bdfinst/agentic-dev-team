// Minimal consumer for the tolerance row.
// Usage: node tolerant_client.mjs URL [--strict] [--prefer=example=NAME]
// The client was written against openapi.yaml, so it knows id, sku and quantity.
// A tolerant client ignores other fields. A strict client rejects them.
import console from "node:console";
import process from "node:process";

const [url, ...flags] = process.argv.slice(2);
const KNOWN = ["id", "sku", "quantity"];
const prefer = flags.find((f) => f.startsWith("--prefer="))?.slice("--prefer=".length);
const response = await globalThis.fetch(url, prefer ? { headers: { Prefer: prefer } } : {});
const order = await response.json();
const unknown = Object.keys(order).filter((key) => !KNOWN.includes(key));
if (flags.includes("--strict") && unknown.length > 0) {
  console.error(`strict client rejects unknown field(s): ${unknown.join(", ")}`);
  process.exit(1);
}
console.log(`ok: order ${order.id} x${order.quantity} (${order.sku})`);
