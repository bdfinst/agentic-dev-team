// Lists orders with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Order {
  id: string;
  customer: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface OrderRowProps {
  order: Order;
  onOpen: (id: string) => void;
}

function OrderRow({ order, onOpen }: OrderRowProps) {
  return (
    <li className="row">
      <span className="row-title">{order.customer}</span>
      <Badge tone={toneFor(order.status)}>{order.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(order.id)}>Open</Button>
    </li>
  );
}

interface OrderBoardProps {
  orders: Order[];
  onOpen: (id: string) => void;
}

export function OrderBoard({ orders, onOpen }: OrderBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = orders.filter((item) => item.customer.toLowerCase().includes(needle));
  if (orders.length === 0) {
    return (
      <div className="empty">
        <h3>Nothing here yet</h3>
        <p>New orders appear as they are created.</p>
      </div>
    );
  }
  return (
    <Panel title="Orders">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <OrderRow key={item.id} order={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
