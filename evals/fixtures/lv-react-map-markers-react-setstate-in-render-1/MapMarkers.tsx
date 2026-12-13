import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

/** Plots delivery markers on a canvas map that follows the container size and the driver's position. */

interface Marker {
  id: string;
  lat: number;
  lng: number;
  label: string;
}

interface Viewport {
  width: number;
  height: number;
}

interface Props {
  markers: Marker[];
  zoom: number;
  onMarkerClick: (marker: Marker) => void;
}

const MarkerPin = memo(function MarkerPin({ marker, onClick }: { marker: Marker; onClick: (marker: Marker) => void }) {
  return (
    <button title={marker.label} onClick={() => onClick(marker)}>
      {marker.label.slice(0, 1)}
    </button>
  );
});

const Legend = memo(function Legend({ style }: { style: { color: string; size: number } }) {
  const [css, setCss] = useState("");

  useEffect(() => {
    setCss(`color:${style.color};font-size:${style.size}px`);
  }, [style]);

  return <p style={{ cssText: css } as never}>Pins</p>;
});

export function MapMarkers({ markers, zoom, onMarkerClick }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [viewport, setViewport] = useState<Viewport>({ width: 0, height: 0 });
  const [driver, setDriver] = useState<GeolocationCoordinates | null>(null);
  const [frame, setFrame] = useState(0);
  const [pinned, setPinned] = useState<string[]>([]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      setViewport({ width: entry.contentRect.width, height: entry.contentRect.height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const watchId = navigator.geolocation.watchPosition((position) => setDriver(position.coords));
    return () => navigator.geolocation.clearWatch(watchId);
  }, []);

  useEffect(() => {
    const id = setInterval(() => {
      setFrame((f) => (f + 1) % 60);
    }, 1000 / 30);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const onResize = () => setFrame(0);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    const canvas = containerRef.current?.querySelector("canvas");
    const context = canvas?.getContext("2d");
    if (!canvas || !context) return;
    context.clearRect(0, 0, viewport.width, viewport.height);
    markers.forEach((m) => {
      context.fillRect((m.lng * zoom) % viewport.width, (m.lat * zoom) % viewport.height, 4, 4);
    });
  }, [markers, zoom, viewport]);

  useEffect(() => {
    setPinned((ids) => ids.filter((id) => markers.some((m) => m.id === id)));
  }, [markers]);

  const nearest = useMemo(() => {
    if (!driver || markers.length === 0) return null;
    return markers.reduce((best, m) =>
      Math.hypot(m.lat - driver.latitude, m.lng - driver.longitude) <
      Math.hypot(best.lat - driver.latitude, best.lng - driver.longitude)
        ? m
        : best,
    );
  }, [markers, driver]);
  const legendStyle = useMemo(() => ({ color: "#334", size: zoom * 2 }), [zoom]);
  if (pinned.length > markers.length) setPinned([]);
  const handleClick = useCallback(
    (marker: Marker) => {
      setPinned((ids) => [...ids, marker.id]);
      onMarkerClick(marker);
    },
    [onMarkerClick],
  );

  return (
    <div ref={containerRef}>
      <canvas width={viewport.width} height={viewport.height} data-frame={frame} />
      <Legend style={legendStyle} />
      {nearest && <p>Nearest: {nearest.label}</p>}
      {markers.map((m) => (
        <MarkerPin key={m.id} marker={m} onClick={handleClick} />
      ))}
      <p>{pinned.length} pinned</p>
    </div>
  );
}
