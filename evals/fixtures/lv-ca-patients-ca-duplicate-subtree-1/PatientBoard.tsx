// Lists patients with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Patient {
  id: string;
  name: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface PatientRowProps {
  patient: Patient;
  onOpen: (id: string) => void;
}

function PatientRow({ patient, onOpen }: PatientRowProps) {
  return (
    <li className="row">
      <span className="row-title">{patient.name}</span>
      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>
    </li>
  );
}

export function ArchivedPatientRow({ patient, onOpen }: PatientRowProps) {
  return (
    <li className="row">
      <span className="row-title">{patient.name}</span>
      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>
    </li>
  );
}

export function FlaggedPatientRow({ patient, onOpen }: PatientRowProps) {
  return (
    <li className="row">
      <span className="row-title">{patient.name}</span>
      <Badge tone={toneFor(patient.status)}>{patient.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(patient.id)}>Open</Button>
    </li>
  );
}

interface PatientBoardProps {
  patients: Patient[];
  onOpen: (id: string) => void;
}

export function PatientBoard({ patients, onOpen }: PatientBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = patients.filter((item) => item.name.toLowerCase().includes(needle));
  if (patients.length === 0) {
    return <EmptyState title="Nothing here yet" hint="New patients appear as they are created." />;
  }
  return (
    <Panel title="Patients">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <PatientRow key={item.id} patient={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
