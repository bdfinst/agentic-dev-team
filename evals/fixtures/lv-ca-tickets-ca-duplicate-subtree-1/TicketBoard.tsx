// Lists tickets with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Ticket {
  id: string;
  subject: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface TicketRowProps {
  ticket: Ticket;
  onOpen: (id: string) => void;
}

function TicketRow({ ticket, onOpen }: TicketRowProps) {
  return (
    <li className="row">
      <span className="row-title">{ticket.subject}</span>
      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>
    </li>
  );
}

export function ArchivedTicketRow({ ticket, onOpen }: TicketRowProps) {
  return (
    <li className="row">
      <span className="row-title">{ticket.subject}</span>
      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>
    </li>
  );
}

export function FlaggedTicketRow({ ticket, onOpen }: TicketRowProps) {
  return (
    <li className="row">
      <span className="row-title">{ticket.subject}</span>
      <Badge tone={toneFor(ticket.status)}>{ticket.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(ticket.id)}>Open</Button>
    </li>
  );
}

interface TicketBoardProps {
  tickets: Ticket[];
  onOpen: (id: string) => void;
}

export function TicketBoard({ tickets, onOpen }: TicketBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = tickets.filter((item) => item.subject.toLowerCase().includes(needle));
  if (tickets.length === 0) {
    return <EmptyState title="Nothing here yet" hint="New tickets appear as they are created." />;
  }
  return (
    <Panel title="Tickets">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <TicketRow key={item.id} ticket={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
