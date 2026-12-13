// Layered application settings: defaults, then the file, then the environment.

export interface Settings {
  port: number;
  host: string;
  features: string[];
  limits: Record<string, number>;
}

const DEFAULT_FEATURES: string[] = ["search", "export"];
const DEFAULT_LIMITS: Record<string, number> = { requests: 100, uploads: 5 };

export function enableFeature(settings: Settings, feature: string): Settings {
  return { ...settings, features: [...settings.features, feature] };
}

export function featureList(extra: string[]): string[] {
  return [...DEFAULT_FEATURES, ...extra];
}

export function sortedFeatures(features: string[]): string[] {
  return [...features].sort();
}

export function reversedFeatures(features: string[]): string[] {
  return [...features].reverse();
}

export function disableFeature(features: string[], index: number): string[] {
  return [...features.slice(0, index), ...features.slice(index + 1)];
}

export function splitFirst(features: string[]): { first: string | undefined; others: string[] } {
  const [first, ...others] = features;
  return { first, others };
}

export function withPort(settings: Settings, port: number): Settings {
  return { ...settings, port };
}

export function withoutLimits(settings: Settings): Omit<Settings, "limits"> {
  const { limits: _limits, ...rest } = settings;
  return rest;
}

export function applyOverrides(base: Settings, overrides: Partial<Settings>): Settings {
  return { ...base, ...overrides };
}

export function mergedLimits(overrides: Record<string, number>): Record<string, number> {
  return { ...DEFAULT_LIMITS, ...overrides };
}

export function isValidPort(port: number): boolean {
  return Number.isInteger(port) && port > 0 && port < 65536;
}

export function parsePort(text: string): number {
  const parsed = Number.parseInt(text, 10);
  return Number.isNaN(parsed) ? 8080 : parsed;
}

export function isCacheStale(loadedAt: number, now: number): boolean {
  return now - loadedAt > 60_000;
}

export function featureLabel(feature: string): string {
  return feature.replace(/-/g, " ");
}

export function featureLabels(features: string[]): string[] {
  return features.map(featureLabel);
}

export function address(settings: Settings): string {
  const origin = `${settings.host}:${settings.port}`;
  (globalThis as any).lastOrigin = origin;
  return `http://${origin}`;
}
