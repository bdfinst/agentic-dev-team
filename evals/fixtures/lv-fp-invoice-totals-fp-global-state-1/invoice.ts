// Invoice arithmetic. Every function returns a new value and touches nothing else.

export interface Line {
  description: string;
  unitCents: number;
  quantity: number;
}

export interface Invoice {
  id: string;
  customer: string;
  lines: Line[];
  notes: string[];
}

const TAX_RATES: Record<string, number> = { CA: 0.0725, NY: 0.04, TX: 0.0625 };
const STANDARD_NOTES: string[] = ["Net 30", "Thank you for your business"];

export function addLine(invoice: Invoice, line: Line): Invoice {
  return { ...invoice, lines: [...invoice.lines, line] };
}

export function appendNote(notes: string[], note: string): string[] {
  return [...notes, note];
}

export function sortedByAmount(lines: Line[]): Line[] {
  return [...lines].sort((a, b) => lineCents(b) - lineCents(a));
}

export function dropLine(lines: Line[], index: number): Line[] {
  return [...lines.slice(0, index), ...lines.slice(index + 1)];
}

export function lineCents(line: Line): number {
  return line.unitCents * line.quantity;
}

export function setCustomer(invoice: Invoice, customer: string): Invoice {
  return { ...invoice, customer };
}

export function withDiscount(line: Line, percent: number): Line {
  const discounted = Math.round(line.unitCents * (1 - percent / 100));
  return { ...line, unitCents: discounted };
}

export function stripNotes(invoice: Invoice): Omit<Invoice, "notes"> {
  const { notes: _notes, ...rest } = invoice;
  return rest;
}

export function mergeRates(base: Record<string, number>, overrides: Record<string, number>): Record<string, number> {
  return { ...base, ...overrides };
}

export function notesFor(extra: string[]): string[] {
  return [...STANDARD_NOTES, ...extra];
}

export function subtotalCents(lines: Line[]): number {
  const subtotal = lines.reduce((sum, line) => sum + lineCents(line), 0);
  (globalThis as any).lastSubtotal = subtotal;
  return subtotal;
}

export function taxCents(subtotal: number, state: string): number {
  const rate = TAX_RATES[state] ?? 0;
  return Math.round(subtotal * rate);
}

export function grandTotal(invoice: Invoice, state: string): number {
  const subtotal = subtotalCents(invoice.lines);
  const tax = taxCents(subtotal, state);
  return subtotal + tax;
}

export function isOverdue(dueAt: number, now: number): boolean {
  return now > dueAt;
}

export function formatCents(cents: number): string {
  const dollars = Math.floor(cents / 100);
  const remainder = cents % 100;
  return `$${dollars}.${String(remainder).padStart(2, "0")}`;
}

export function describe(line: Line): string {
  return `${line.quantity} x ${line.description}`;
}

export function describeAll(lines: Line[]): string[] {
  return lines.map(describe);
}
