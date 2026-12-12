export function toMinor(amount: string): number {
  const [whole, cents = "0"] = amount.split(".");
  return Number(whole) * 100 + Number(cents.padEnd(2, "0").slice(0, 2));
}
