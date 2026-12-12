// Lists tasks with a search box and a status badge per row.
import { useState } from "react";
import { Badge, Button, EmptyState, Panel, TextField } from "./ui";

export type Status = "open" | "late" | "closed";

export interface Task {
  id: string;
  summary: string;
  status: Status;
}

function toneFor(status: Status): "warn" | "ok" | "neutral" {
  if (status === "late") return "warn";
  return status === "closed" ? "ok" : "neutral";
}

interface TaskRowProps {
  task: Task;
  onOpen: (id: string) => void;
}

function TaskRow({ task, onOpen }: TaskRowProps) {
  return (
    <li className="row">
      <span className="row-title">{task.summary}</span>
      <Badge tone={toneFor(task.status)}>{task.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>
    </li>
  );
}

export function ArchivedTaskRow({ task, onOpen }: TaskRowProps) {
  return (
    <li className="row">
      <span className="row-title">{task.summary}</span>
      <Badge tone={toneFor(task.status)}>{task.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>
    </li>
  );
}

export function FlaggedTaskRow({ task, onOpen }: TaskRowProps) {
  return (
    <li className="row">
      <span className="row-title">{task.summary}</span>
      <Badge tone={toneFor(task.status)}>{task.status}</Badge>
      <Button variant="ghost" onClick={() => onOpen(task.id)}>Open</Button>
    </li>
  );
}

interface TaskBoardProps {
  tasks: Task[];
  onOpen: (id: string) => void;
}

export function TaskBoard({ tasks, onOpen }: TaskBoardProps) {
  const [query, setQuery] = useState("");
  const needle = query.toLowerCase();
  const shown = tasks.filter((item) => item.summary.toLowerCase().includes(needle));
  if (tasks.length === 0) {
    return <EmptyState title="Nothing here yet" hint="New tasks appear as they are created." />;
  }
  return (
    <Panel title="Tasks">
      <TextField label="Search" value={query} onChange={setQuery} />
      <ul>
        {shown.map((item) => (
          <TaskRow key={item.id} task={item} onOpen={onOpen} />
        ))}
      </ul>
    </Panel>
  );
}
