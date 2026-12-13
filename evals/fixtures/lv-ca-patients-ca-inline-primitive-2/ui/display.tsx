import type { ReactNode } from "react";

interface BadgeProps {
  tone: "warn" | "ok" | "neutral";
  children: ReactNode;
}

export function Badge({ tone, children }: BadgeProps) {
  return <span className={`care-badge care-badge-${tone}`}>{children}</span>;
}

interface EmptyStateProps {
  title: string;
  hint: string;
}

export function EmptyState({ title, hint }: EmptyStateProps) {
  return (
    <div className="care-empty">
      <h3>{title}</h3>
      <p>{hint}</p>
    </div>
  );
}

interface PanelProps {
  title: string;
  children: ReactNode;
}

export function Panel({ title, children }: PanelProps) {
  return (
    <section className="care-panel">
      <h2>{title}</h2>
      {children}
    </section>
  );
}
