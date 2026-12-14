// Playback queue operations. Each one returns the next queue instead of editing it.

export interface Track {
  id: string;
  title: string;
  seconds: number;
  plays: number;
}

export interface Queue {
  tracks: Track[];
  cursor: number;
}

const INTRO_JINGLES: Track[] = [{ id: "jingle-1", title: "Station ID", seconds: 4, plays: 0 }];

export function enqueue(tracks: Track[], track: Track): Track[] {
  return [...tracks, track];
}

export function mostPlayed(tracks: Track[]): Track[] {
  return [...tracks].sort((a, b) => b.plays - a.plays);
}

export function playOrderReversed(tracks: Track[]): Track[] {
  return [...tracks].reverse();
}

export function removeTrack(tracks: Track[], index: number): Track[] {
  return [...tracks.slice(0, index), ...tracks.slice(index + 1)];
}

export function advance(queue: Queue): Queue {
  return { ...queue, cursor: queue.cursor + 1 };
}

export function rewind(queue: Queue): Queue {
  return { ...queue, cursor: Math.max(0, queue.cursor - 1) };
}

export function countPlay(track: Track): Track {
  return { ...track, plays: track.plays + 1 };
}

export function withoutPlays(track: Track): Omit<Track, "plays"> {
  const { plays: _plays, ...rest } = track;
  return rest;
}

export function patchTrack(track: Track, patch: Partial<Track>): Track {
  return { ...track, ...patch };
}

export function withJingles(tracks: Track[]): Track[] {
  return [...INTRO_JINGLES, ...tracks];
}

export function runtimeSeconds(tracks: Track[]): number {
  const total = tracks.reduce((sum, track) => sum + track.seconds, 0);
  (globalThis as any).lastRuntime = total;
  return total;
}

export function isFinished(queue: Queue): boolean {
  return queue.cursor >= queue.tracks.length;
}

export function formatClock(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

export function trackTitle(track: Track): string {
  return track.title;
}

export function titles(tracks: Track[]): string[] {
  return tracks.map(trackTitle);
}

export function nextUp(queue: Queue): Track | undefined {
  const upcoming = queue.cursor + 1;
  return queue.tracks[upcoming];
}
