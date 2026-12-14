// Lists shipments with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Shipment {
  id: string;
  carrier: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface ShipmentRowProps {
  shipment: Shipment;
  onOpen: (id: string) => void;
}

function ShipmentRow({ shipment, onOpen }: ShipmentRowProps) {
  return (
    <li className="row">
      <span className="row-title">{shipment.carrier}</span>
      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>
    </li>
  );
}

export function ArchivedShipmentRow({ shipment, onOpen }: ShipmentRowProps) {
  return (
    <li className="row">
      <span className="row-title">{shipment.carrier}</span>
      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>
    </li>
  );
}

export function FlaggedShipmentRow({ shipment, onOpen }: ShipmentRowProps) {
  return (
    <li className="row">
      <span className="row-title">{shipment.carrier}</span>
      <Badge tone={toneFor(shipment.status)}>{shipment.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(shipment.id)}>Open</Button>
    </li>
  );
}

interface ShipmentBoardProps {
  shipments: Shipment[];
  onOpen: (id: string) => void;
}

export function ShipmentBoard({ shipments, onOpen }: ShipmentBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = shipments.filter((item) => item.carrier.toLowerCase().includes(needle));
  if (shipments.length === 0) {
    return <EmptyState title="Nothing here yet" hint="New shipments appear as they are created." />;
  }
  return (
    <Panel title="Shipments">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <ShipmentRow key={item.id} shipment={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
