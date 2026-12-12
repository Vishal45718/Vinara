"use client";

import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Cover } from "@/components/ui/Cover";

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  const mins = Math.floor(whole / 60);
  const secs = whole % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

export function PlayerBar() {
  const {
    audioRef,
    playback,
    queue,
    currentTrack,
    canNext,
    canPrevious,
    muted,
    togglePlayback,
    next,
    previous,
    toggleShuffle,
    cycleRepeat,
    seek,
    setVolume,
    toggleMute,
  } = usePlayerContext();

  const hasTrack = currentTrack !== null;
  const isPlaying = playback.status === "playing";
  const duration = playback.duration > 0 ? playback.duration : (currentTrack?.durationMs ?? 0) / 1000;

  return (
    <footer
      aria-label="Player"
      className="fixed inset-x-0 bottom-0 z-10 flex h-player items-center gap-4 border-t border-line bg-surface px-4 md:px-6"
    >
      <audio ref={audioRef} aria-label="Persistent player audio" className="hidden" />

      <div className="flex w-1/3 min-w-0 items-center gap-3">
        <Cover className="h-14 w-14 shrink-0" />
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold">{currentTrack?.title ?? "Nothing playing"}</p>
          <p className="truncate text-xs text-muted">{currentTrack?.artistName ?? "Pick a song to start listening"}</p>
        </div>
      </div>

      <div className="flex flex-1 flex-col items-center gap-2">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={toggleShuffle}
            aria-label="Shuffle"
            aria-pressed={queue.shuffle}
            className={`h-8 w-8 rounded-full text-xs transition-colors ${
              queue.shuffle ? "text-accent" : "text-muted hover:text-ink"
            }`}
          >
            ⇄
          </button>
          <button
            type="button"
            disabled={!canPrevious}
            onClick={previous}
            aria-label="Previous"
            className="h-8 w-8 rounded-full text-muted hover:text-ink disabled:opacity-40"
          >
            ⏮
          </button>
          <button
            type="button"
            disabled={!hasTrack}
            onClick={togglePlayback}
            aria-label={isPlaying ? "Pause" : "Play"}
            className="grid h-10 w-10 place-items-center rounded-full bg-accent text-on-accent disabled:opacity-40"
          >
            {isPlaying ? "⏸" : "▶"}
          </button>
          <button
            type="button"
            disabled={!canNext}
            onClick={next}
            aria-label="Next"
            className="h-8 w-8 rounded-full text-muted hover:text-ink disabled:opacity-40"
          >
            ⏭
          </button>
          <button
            type="button"
            onClick={cycleRepeat}
            aria-label={`Repeat: ${queue.repeat}`}
            className={`h-8 w-8 rounded-full text-xs transition-colors ${
              queue.repeat !== "off" ? "text-accent" : "text-muted hover:text-ink"
            }`}
          >
            {queue.repeat === "one" ? "↻1" : "↻"}
          </button>
        </div>
        <div className="flex w-full max-w-xl items-center gap-3 text-xs text-faint">
          <span>{formatTime(playback.currentTime)}</span>
          <input
            type="range"
            aria-label="Seek"
            min={0}
            max={duration > 0 ? duration : 100}
            step={0.1}
            disabled={!hasTrack}
            value={Math.min(playback.currentTime, duration > 0 ? duration : 100)}
            onChange={(e) => seek(Number(e.target.value))}
            className="h-1 flex-1 cursor-pointer accent-accent disabled:opacity-40"
          />
          <span>{formatTime(duration)}</span>
        </div>
      </div>

      <div className="hidden w-1/3 items-center justify-end gap-2 text-xs text-faint md:flex">
        <button
          type="button"
          onClick={toggleMute}
          aria-label={muted || playback.volume === 0 ? "Unmute" : "Mute"}
          className="h-8 w-8 rounded-full text-muted hover:text-ink"
        >
          {muted || playback.volume === 0 ? "🔇" : "🔊"}
        </button>
        <input
          type="range"
          aria-label="Volume"
          min={0}
          max={1}
          step={0.05}
          value={muted ? 0 : playback.volume}
          onChange={(e) => setVolume(Number(e.target.value))}
          className="h-1 w-24 cursor-pointer accent-accent"
        />
      </div>
    </footer>
  );
}
