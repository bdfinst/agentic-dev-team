import { describe, it, expect } from "vitest";
import { alertLowStock, type Gateway, type Sku } from "../src/low-stock";

function gateway(): Gateway & { readonly calls: string[] } {
  const calls: string[] = [];
  return {
    calls,
    send: async (to, message) => {
      calls.push(`${to}: ${message}`);
    },
  };
}

function sku(overrides: Partial<Sku> = {}): Sku {
  return {
    code: "A-1",
    stock: 2,
    reorderLevel: 5,
    urgent: false,
    buyerEmail: "buyer@example.com",
    buyerPhone: "+15550100",
    ...overrides,
  };
}

describe("alertLowStock", () => {
  it("emails the buyer when stock is below the reorder level", async () => {
    const email = gateway();
    const sent = await alertLowStock(sku(), { email, sms: gateway() });
    expect(sent).toEqual(["email"]);
    expect(email.calls).toHaveLength(1);
  });

  it("alerts an urgent SKU by email and SMS", async () => {
    const email = gateway();
    const sent = await alertLowStock(sku({ urgent: true }), {
      email,
      sms: gateway(),
    });
    expect(sent).toEqual(["email", "sms"]);
    expect(email.calls).toHaveLength(1);
  });

  it("sends nothing at the reorder level", async () => {
    const email = gateway();
    const sms = gateway();
    const sent = await alertLowStock(sku({ stock: 5 }), { email, sms });
    expect(sent).toEqual([]);
    expect(email.calls).toHaveLength(0);
    expect(sms.calls).toHaveLength(0);
  });
});
