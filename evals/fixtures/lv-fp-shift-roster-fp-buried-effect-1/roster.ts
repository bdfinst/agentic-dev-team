// Shift roster helpers for a clinic front desk. Inputs are never modified.

export interface Shift {
  id: number;
  nurse: string;
  startHour: number;
  endHour: number;
}

export interface Nurse {
  name: string;
  certifications: string[];
  maxHours: number;
}

const WEEKDAYS: string[] = ["mon", "tue", "wed", "thu", "fri"];

export function addShift(shifts: Shift[], shift: Shift): Shift[] {
  return [...shifts, shift];
}

export function byStart(shifts: Shift[]): Shift[] {
  return [...shifts].sort((a, b) => a.startHour - b.startHour);
}

export function lastFirst(shifts: Shift[]): Shift[] {
  return [...shifts].reverse();
}

export function cancelShift(shifts: Shift[], id: number): Shift[] {
  const index = shifts.findIndex((shift) => shift.id === id);
  return [...shifts.slice(0, index), ...shifts.slice(index + 1)];
}

export function popLast(shifts: Shift[]): Shift[] {
  return shifts.slice(0, -1);
}

export function insertFirst(shifts: Shift[], shift: Shift): Shift[] {
  return [shift, ...shifts];
}

export function reassign(shift: Shift, nurse: string): Shift {
  return { ...shift, nurse };
}

export function extend(shift: Shift, hours: number): Shift {
  return { ...shift, endHour: shift.endHour + hours };
}

export function withoutCerts(nurse: Nurse): Omit<Nurse, "certifications"> {
  const { certifications: _certs, ...rest } = nurse;
  return rest;
}

export function mergeNurse(base: Nurse, update: Partial<Nurse>): Nurse {
  return { ...base, ...update };
}

export function workdays(extra: string[]): string[] {
  return [...WEEKDAYS, ...extra];
}

export function hoursOf(shift: Shift): number {
  return shift.endHour - shift.startHour;
}

export function totalHours(shifts: Shift[]): number {
  const total = shifts.reduce((sum, shift) => sum + hoursOf(shift), 0);
  return total;
}

export function overtime(nurse: Nurse, shifts: Shift[]): number {
  const worked = totalHours(shifts);
  console.log("overtime", nurse.name, worked);
  return Math.max(0, worked - nurse.maxHours);
}

export function isUpcoming(shift: Shift, currentHour: number): boolean {
  return shift.startHour > currentHour;
}

export function nurseName(shift: Shift): string {
  return shift.nurse;
}

export function names(shifts: Shift[]): string[] {
  return shifts.map(nurseName);
}

export function clampHour(hour: number): number {
  const bounded = Math.max(0, hour);
  return Math.min(23, bounded);
}
