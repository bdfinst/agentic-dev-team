import type { ReactNode } from "react";

interface TooltipProps {
  text: string;
  children: ReactNode;
}

export function Tooltip({ text, children }: TooltipProps) {
  return (
    <span className="stay-tooltip" title={text}>
      {children}
    </span>
  );
}

export function Spinner({ label }: { label: string }) {
  return <span className="stay-spinner" role="status" aria-label={label} />;
}
