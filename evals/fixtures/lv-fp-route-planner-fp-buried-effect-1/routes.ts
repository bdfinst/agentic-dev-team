// Delivery route planning. Stops and routes are treated as immutable values.

export interface Stop {
  id: string;
  address: string;
  windowStart: number;
  windowEnd: number;
  parcels: number;
}

export interface Route {
  driver: string;
  stops: Stop[];
  capacity: number;
}

const DEPOT_CHECKS: string[] = ["fuel", "tires", "scanner"];

export function addStop(route: Route, stop: Stop): Route {
  return { ...route, stops: [...route.stops, stop] };
}

export function earliestFirst(stops: Stop[]): Stop[] {
  return [...stops].sort((a, b) => a.windowStart - b.windowStart);
}

export function returnLeg(stops: Stop[]): Stop[] {
  return [...stops].reverse();
}

export function skipStop(stops: Stop[], index: number): Stop[] {
  return [...stops.slice(0, index), ...stops.slice(index + 1)];
}

export function dequeueStop(stops: Stop[]): { stop: Stop | undefined; remaining: Stop[] } {
  const [stop, ...remaining] = stops;
  return { stop, remaining };
}

export function assignDriver(route: Route, driver: string): Route {
  return { ...route, driver };
}

export function widenWindow(stop: Stop, minutes: number): Stop {
  return { ...stop, windowEnd: stop.windowEnd + minutes };
}

export function withoutParcels(stop: Stop): Omit<Stop, "parcels"> {
  const { parcels: _parcels, ...rest } = stop;
  return rest;
}

export function overrideRoute(route: Route, overrides: Partial<Route>): Route {
  return { ...route, ...overrides };
}

export function checklist(extra: string[]): string[] {
  return [...DEPOT_CHECKS, ...extra];
}

export function parcelCount(stops: Stop[]): number {
  const total = stops.reduce((sum, stop) => sum + stop.parcels, 0);
  return total;
}

export function overCapacity(route: Route): boolean {
  return parcelCount(route.stops) > route.capacity;
}

export function isLate(stop: Stop, arrival: number): boolean {
  console.log("lateness check", stop.id, arrival);
  return arrival > stop.windowEnd;
}

export function stopLabel(stop: Stop): string {
  return `${stop.id} ${stop.address}`;
}

export function labels(stops: Stop[]): string[] {
  return stops.map(stopLabel);
}

export function etaMinutes(distanceKm: number): number {
  const speedKmPerMin = 0.6;
  return Math.ceil(distanceKm / speedKmPerMin);
}
