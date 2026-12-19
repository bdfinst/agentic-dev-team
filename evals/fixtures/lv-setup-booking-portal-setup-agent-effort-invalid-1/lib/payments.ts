import { config } from "./config";

export async function chargeDeposit(cents: number): Promise<string> {
  const response = await fetch(`${config.paymentsUrl}/charges`, {
    method: "POST",
    body: JSON.stringify({ cents }),
  });
  return (await response.json()).id;
}
