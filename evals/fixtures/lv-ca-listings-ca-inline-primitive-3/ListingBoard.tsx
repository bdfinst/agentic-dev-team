// Lists listings with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Listing {
  id: string;
  headline: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface ListingRowProps {
  listing: Listing;
  onOpen: (id: string) => void;
}

function ListingRow({ listing, onOpen }: ListingRowProps) {
  return (
    <li className="row">
      <span className="row-title">{listing.headline}</span>
      <Badge tone={toneFor(listing.status)}>{listing.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(listing.id)}>Open</Button>
    </li>
  );
}

interface ListingBoardProps {
  listings: Listing[];
  onOpen: (id: string) => void;
}

export function ListingBoard({ listings, onOpen }: ListingBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = listings.filter((item) => item.headline.toLowerCase().includes(needle));
  if (listings.length === 0) {
    return (
      <div className="empty">
        <h3>Nothing here yet</h3>
        <p>New listings appear as they are created.</p>
      </div>
    );
  }
  return (
    <Panel title="Listings">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <ListingRow key={item.id} listing={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
