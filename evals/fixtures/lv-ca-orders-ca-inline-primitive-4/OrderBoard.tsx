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
    return <EmptyState title="Nothing here yet" hint="New orders appear as they are created." />;
  }
  return (
    <Panel title="Orders">
      <label>
        Search
        <input value={query} onChange={(event) => setQuery(event.target.value)} />
      </label>
      <ul>
        {shown.map((item) => (
          <OrderRow key={item.id} order={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
