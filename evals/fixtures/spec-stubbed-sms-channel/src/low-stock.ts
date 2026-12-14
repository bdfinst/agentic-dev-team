export type Channel = "email" | "sms";

export interface Sku {
  readonly code: string;
  readonly stock: number;
  readonly reorderLevel: number;
  readonly urgent: boolean;
  readonly buyerEmail: string;
  readonly buyerPhone: string;
}

export interface Gateway {
  send(to: string, message: string): Promise<void>;
}

export interface Gateways {
  readonly email: Gateway;
  readonly sms: Gateway;
}

export async function alertLowStock(
  sku: Sku,
  gateways: Gateways,
): Promise<Channel[]> {
  if (sku.stock >= sku.reorderLevel) {
    return [];
  }
  const message = `${sku.code} is down to ${sku.stock} (reorder at ${sku.reorderLevel})`;
  const channels: Channel[] = sku.urgent ? ["email", "sms"] : ["email"];
  const sent: Channel[] = [];
  for (const channel of channels) {
    if (channel === "email") {
      await gateways.email.send(sku.buyerEmail, message);
    }
    sent.push(channel);
  }
  return sent;
}
