import { listRooms } from "../../lib/rooms";

export default async function RoomsPage() {
  const rooms = await listRooms();
  return (
    <ul>
      {rooms.map((room) => (
        <li key={room.id}>{room.name}</li>
      ))}
    </ul>
  );
}
