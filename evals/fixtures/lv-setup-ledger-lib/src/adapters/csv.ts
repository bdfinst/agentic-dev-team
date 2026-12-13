import { toMinor } from "../core/money";

export function parseRow(row: string): { account: string; minor: number } {
  const [account, amount] = row.split(",");
  return { account, minor: toMinor(amount) };
}
