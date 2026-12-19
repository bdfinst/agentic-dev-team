import { createContext, memo, useCallback, useEffect, useMemo, useRef, useState } from "react";

/** A video player that tracks playback position, buffering and a resume point saved per video. */

interface Props {
  videoId: string;
  src: string;
  autoplay: boolean;
  onEnded: (videoId: string) => void;
}

const PlaybackContext = createContext({ position: 0, playing: false });

const SeekBar = memo(function SeekBar({ position, onSeek }: { position: number; onSeek: (to: number) => void }) {
  return <input type="range" value={position} onChange={(event) => onSeek(Number(event.target.value))} />;
});

export function VideoPlayer({ videoId, src, autoplay, onEnded }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const onEndedRef = useRef(onEnded);
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [buffering, setBuffering] = useState(false);
  const [bufferedSeconds, setBufferedSeconds] = useState(0);
  const [resumeAt, setResumeAt] = useState<number | null>(null);

  useEffect(() => {
    onEndedRef.current = onEnded;
  }, [onEnded]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const onTime = () => setPosition(video.currentTime);
    const onPlay = () => setPlaying(true);
    const onPause = () => setPlaying(false);
    const onWaiting = () => setBuffering(true);
    const onPlaying = () => setBuffering(false);
    const onFinish = () => onEndedRef.current(videoId);
    video.addEventListener("timeupdate", onTime);
    video.addEventListener("play", onPlay);
    video.addEventListener("pause", onPause);
    video.addEventListener("waiting", onWaiting);
    video.addEventListener("playing", onPlaying);
    video.addEventListener("ended", onFinish);
    return () => {
      video.removeEventListener("timeupdate", onTime);
      video.removeEventListener("play", onPlay);
      video.removeEventListener("pause", onPause);
      video.removeEventListener("waiting", onWaiting);
      video.removeEventListener("playing", onPlaying);
      video.removeEventListener("ended", onFinish);
    };
  }, [videoId]);

  useEffect(() => {
    const saved = localStorage.getItem(`resume:${videoId}`);
    setResumeAt(saved ? Number(saved) : null);
  }, [videoId]);

  useEffect(() => {
    if (resumeAt !== null && videoRef.current) videoRef.current.currentTime = resumeAt;
    if (autoplay) videoRef.current?.play();
  }, [resumeAt, autoplay]);

  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      localStorage.setItem(`resume:${videoId}`, String(videoRef.current?.currentTime ?? 0));
    }, 5000);
    return () => clearInterval(id);
  }, [playing, videoId]);

  useEffect(() => {
    if (!buffering) return;
    const id = setInterval(() => {
      setBufferedSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(id);
  }, [buffering]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement;
      if (event.code === "Space" && !typing) {
        event.preventDefault();
        if (playing) videoRef.current?.pause();
        else videoRef.current?.play();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [playing]);

  const handleSeek = useCallback((to: number) => {
    if (videoRef.current) videoRef.current.currentTime = to;
  }, []);
  const playback = useMemo(() => ({ position, playing }), [position, playing]);
  if (position > 0 && resumeAt === null) setResumeAt(position);

  return (
    <PlaybackContext.Provider value={playback}>
      <video ref={videoRef} src={src} />
      {buffering && <p>Buffering ({bufferedSeconds}s)</p>}
      <SeekBar position={position} onSeek={handleSeek} />
    </PlaybackContext.Provider>
  );
}
