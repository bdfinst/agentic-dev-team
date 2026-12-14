export type Room = { id: string; name: string };

export async function listRooms(): Promise<Room[]> {
  return [{ id: "r1", name: "Harbor view double" }];
}
