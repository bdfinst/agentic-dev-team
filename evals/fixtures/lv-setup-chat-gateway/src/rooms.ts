const members = new Map<string, Set<(text: string) => void>>();

export function broadcast(room: string, text: string): void {
  for (const send of members.get(room) ?? []) send(text);
}
