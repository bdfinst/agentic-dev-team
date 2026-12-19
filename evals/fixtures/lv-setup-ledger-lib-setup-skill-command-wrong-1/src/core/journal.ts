export type Line = { account: string; minor: number };

export function post(lines: Line[], postedOn: string): { postedOn: string; lines: Line[] } {
  const total = lines.reduce((sum, line) => sum + line.minor, 0);
  if (total !== 0) throw new Error("entry does not balance");
  return { postedOn, lines };
}
