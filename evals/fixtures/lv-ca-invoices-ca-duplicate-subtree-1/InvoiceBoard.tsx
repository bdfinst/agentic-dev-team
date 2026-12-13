// Lists invoices with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Invoice {
  id: string;
  vendor: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface InvoiceRowProps {
  invoice: Invoice;
  onOpen: (id: string) => void;
}

function InvoiceRow({ invoice, onOpen }: InvoiceRowProps) {
  return (
    <li className="row">
      <span className="row-title">{invoice.vendor}</span>
      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>
    </li>
  );
}

export function ArchivedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {
  return (
    <li className="row">
      <span className="row-title">{invoice.vendor}</span>
      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>
    </li>
  );
}

export function FlaggedInvoiceRow({ invoice, onOpen }: InvoiceRowProps) {
  return (
    <li className="row">
      <span className="row-title">{invoice.vendor}</span>
      <Badge tone={toneFor(invoice.status)}>{invoice.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(invoice.id)}>Open</Button>
    </li>
  );
}

interface InvoiceBoardProps {
  invoices: Invoice[];
  onOpen: (id: string) => void;
}

export function InvoiceBoard({ invoices, onOpen }: InvoiceBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = invoices.filter((item) => item.vendor.toLowerCase().includes(needle));
  if (invoices.length === 0) {
    return <EmptyState title="Nothing here yet" hint="New invoices appear as they are created." />;
  }
  return (
    <Panel title="Invoices">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <InvoiceRow key={item.id} invoice={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
