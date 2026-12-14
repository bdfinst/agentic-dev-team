import type { WebSocket } from "ws";

import { broadcast } from "../rooms";
import { SaySchema } from "../schemas/say";

export function handleSay(socket: WebSocket, raw: string): void {
  const parsed = SaySchema.safeParse(JSON.parse(raw));
  if (!parsed.success) {
    socket.close(4400, "bad message");
    return;
  }
  broadcast(parsed.data.room, parsed.data.text);
}
