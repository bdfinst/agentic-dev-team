// Lists bookings with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Booking {
  id: string;
  guest: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface BookingRowProps {
  booking: Booking;
  onOpen: (id: string) => void;
}

function BookingRow({ booking, onOpen }: BookingRowProps) {
  return (
    <li className="row">
      <span className="row-title">{booking.guest}</span>
      <Badge tone={toneFor(booking.status)}>{booking.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(booking.id)}>Open</Button>
    </li>
  );
}

interface BookingBoardProps {
  bookings: Booking[];
  onOpen: (id: string) => void;
}

export function BookingBoard({ bookings, onOpen }: BookingBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = bookings.filter((item) => item.guest.toLowerCase().includes(needle));
  if (bookings.length === 0) {
    return (
      <div className="empty">
        <h3>Nothing here yet</h3>
        <p>New bookings appear as they are created.</p>
      </div>
    );
  }
  return (
    <Panel title="Bookings">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <BookingRow key={item.id} booking={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
