import type { ReactNode } from "react";

interface ButtonProps {
  variant?: "primary" | "ghost";
  onClick: () => void;
  children: ReactNode;
}

export function Button({ variant = "primary", onClick, children }: ButtonProps) {
  return (
    <button type="button" className={`shop-btn shop-btn-${variant}`} onClick={onClick}>
      {children}
    </button>
  );
}

interface TextFieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
}

export function TextField({ label, value, onChange }: TextFieldProps) {
  return (
    <label className="shop-field">
      <span>{label}</span>
      <input value={value} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
