import { createContext, memo, useCallback, useEffect, useMemo, useState } from "react";

/** Polls a metrics endpoint, shows an offline banner and raises alerts above a limit. */

export interface Metric {
  id: string;
  label: string;
  value: number;
}

interface Props {
  endpoint: string;
  refreshMs: number;
  limit: number;
  onAlert: (metric: Metric) => void;
}

const LimitContext = createContext({ limit: 0 });

const Row = memo(function Row({ metric, onPick }: { metric: Metric; onPick: (id: string) => void }) {
  return (
    <li onClick={() => onPick(metric.id)}>
      {metric.label}: {metric.value}
    </li>
  );
});

const Sparkline = memo(function Sparkline({ options, points }: { options: { max: number }; points: number[] }) {
  const [path, setPath] = useState("");

  useEffect(() => {
    setPath(points.map((p, i) => `${i},${Math.min(p, options.max)}`).join(" "));
  }, [options, points]);

  return <polyline points={path} />;
});

export function MetricsPanel({ endpoint, refreshMs, limit, onAlert }: Props) {
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [secondsSince, setSecondsSince] = useState(0);
  const [online, setOnline] = useState(true);
  const [history, setHistory] = useState<number[]>([]);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      const response = await fetch(endpoint);
      const body: Metric[] = await response.json();
      if (!cancelled) {
        setMetrics(body);
        setSecondsSince(0);
      }
    };
    load();
    const timer = setInterval(load, refreshMs);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [endpoint, refreshMs]);

  useEffect(() => {
    const tick = setInterval(() => {
      setSecondsSince((s) => s + 1);
    }, 1000);
    return () => clearInterval(tick);
  }, []);

  useEffect(() => {
    const goOnline = () => setOnline(true);
    const goOffline = () => setOnline(false);
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
    };
  }, []);

  const overLimit = useMemo(() => metrics.filter((m) => m.value > limit), [metrics, limit]);
  const sorted = useMemo(() => [...metrics].sort((a, b) => b.value - a.value), [metrics]);
  if (selected && !metrics.some((m) => m.id === selected)) setSelected(null);

  useEffect(() => {
    overLimit.forEach(onAlert);
  }, [overLimit, onAlert]);

  useEffect(() => {
    setHistory((h) => [...h.slice(-19), sorted[0]?.value ?? 0]);
  }, [sorted]);

  const handlePick = useCallback((id: string) => setSelected(id), []);
  const limitValue = useMemo(() => ({ limit }), [limit]);
  const chartOptions = useMemo(() => ({ max: limit * 2 }), [limit]);

  return (
    <LimitContext.Provider value={limitValue}>
      <p>{online ? `Updated ${secondsSince}s ago` : "Offline"}</p>
      <Sparkline options={chartOptions} points={history} />
      <ul>
        {sorted.map((m) => (
          <Row key={m.id} metric={m} onPick={handlePick} />
        ))}
      </ul>
      {selected && <p>Selected: {selected}</p>}
    </LimitContext.Provider>
  );
}
