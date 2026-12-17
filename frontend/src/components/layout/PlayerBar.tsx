"use client";

import { useEffect, useState } from "react";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { QueueDrawer } from "@/components/player/QueueDrawer";
import { Cover } from "@/components/ui/Cover";
import type { PlaybackQualityCap } from "@/lib/player/engine";
import { shouldIgnorePlayerShortcut } from "@/lib/player/tracking";

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  const mins = Math.floor(whole / 60);
  const secs = whole % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

function parseQualityCap(value: string): PlaybackQualityCap {
  if (value === "64") return 64;
  if (value === "128") return 128;
  if (value === "320") return 320;
  return "auto";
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
    setQualityCap,
    retryPlayback,
    clearError,
  } = usePlayerContext();

  const [queueOpen, setQueueOpen] = useState(false);

  const hasTrack = currentTrack !== null;
  const isPlaying = playback.status === "playing";
  const isLoading = playback.status === "loading";
  const duration = playback.duration > 0 ? playback.duration : (currentTrack?.durationMs ?? 0) / 1000;
  const seekMax = duration > 0 ? duration : 100;
  const seekValue = Math.min(playback.currentTime, seekMax);
  const effectiveVolume = muted ? 0 : playback.volume;

  // Global keyboard shortcuts (Space = play/pause, m = mute) when not typing in controls.
  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (shouldIgnorePlayerShortcut(event.target)) return;

      if (event.code === "Space" && hasTrack) {
        event.preventDefault();
        togglePlayback();
      } else if (event.key.toLowerCase() === "m") {
        event.preventDefault();
        toggleMute();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [hasTrack, toggleMute, togglePlayback]);

  return (
    <>
      <QueueDrawer open={queueOpen} onClose={() => setQueueOpen(false)} />
      <footer
        aria-label="Player"
        className="fixed inset-x-0 bottom-0 z-10 flex h-player items-center gap-3 border-t border-line bg-surface px-4 md:gap-4 md:px-6"
      >
        <audio ref={audioRef} aria-label="Persistent player audio" className="hidden" />

        {playback.error ? (
          <div
            role="alert"
            className="absolute bottom-[calc(var(--player-height)+0.5rem)] left-4 right-4 z-20 flex flex-wrap items-center justify-between gap-3 rounded-tile border border-danger bg-surface px-4 py-2 text-xs text-danger shadow-lg md:left-auto md:right-6 md:max-w-lg"
          >
            <span className="min-w-0 flex-1 truncate">{playback.error}</span>
            <div className="flex items-center gap-2">
              {hasTrack ? (
                <button
                  type="button"
                  onClick={retryPlayback}
                  className="rounded-control border border-line bg-raised px-2.5 py-1 font-semibold text-content hover:bg-hover"
                >
                  Retry
                </button>
              ) : null}
              <button
                type="button"
                onClick={clearError}
                aria-label="Dismiss playback error"
                className="rounded-control px-2 py-1 text-muted hover:bg-raised hover:text-content"
              >
                Dismiss
              </button>
            </div>
          </div>
        ) : null}

        <div className="flex min-w-0 flex-1 items-center gap-3 md:w-1/3 md:flex-none">
          <Cover className="h-12 w-12 shrink-0 md:h-14 md:w-14" />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-content">
              {currentTrack?.title ?? "Nothing playing"}
            </p>
            <p className="truncate text-xs text-muted">
              {currentTrack?.artistName ?? "Pick a song to start listening"}
              {isLoading ? " · Loading…" : ""}
            </p>
          </div>
        </div>

        <div className="flex flex-1 flex-col items-center gap-1.5 md:gap-2">
          <div className="flex items-center gap-2 md:gap-3">
            <button
              type="button"
              onClick={toggleShuffle}
              aria-label="Shuffle"
              aria-pressed={queue.shuffle}
              className={`hidden h-8 w-8 rounded-full text-xs transition-colors sm:grid sm:place-items-center ${
                queue.shuffle ? "text-accent" : "text-muted hover:text-content"
              }`}
            >
              ⇄
            </button>
            <button
              type="button"
              disabled={!canPrevious}
              onClick={previous}
              aria-label="Previous"
              className="h-8 w-8 rounded-full text-muted transition-colors hover:text-content disabled:opacity-40"
            >
              ⏮
            </button>
            <button
              type="button"
              disabled={!hasTrack}
              onClick={togglePlayback}
              aria-label={isPlaying ? "Pause" : "Play"}
              className="grid h-10 w-10 place-items-center rounded-full bg-accent text-on-accent transition-colors hover:bg-accent-strong disabled:opacity-40"
            >
              {isPlaying ? "⏸" : "▶"}
            </button>
            <button
              type="button"
              disabled={!canNext}
              onClick={next}
              aria-label="Next"
              className="h-8 w-8 rounded-full text-muted transition-colors hover:text-content disabled:opacity-40"
            >
              ⏭
            </button>
            <button
              type="button"
              onClick={cycleRepeat}
              aria-label={`Repeat: ${queue.repeat}`}
              className={`hidden h-8 w-8 rounded-full text-xs transition-colors sm:grid sm:place-items-center ${
                queue.repeat !== "off" ? "text-accent" : "text-muted hover:text-content"
              }`}
            >
              {queue.repeat === "one" ? "↻1" : "↻"}
            </button>
          </div>
          <div className="flex w-full max-w-xl items-center gap-2 text-xs tabular-nums text-faint md:gap-3">
            <span>{formatTime(playback.currentTime)}</span>
            <input
              type="range"
              aria-label="Seek"
              aria-valuetext={`${formatTime(playback.currentTime)} of ${formatTime(duration)}`}
              min={0}
              max={seekMax}
              step={0.1}
              disabled={!hasTrack}
              value={seekValue}
              onChange={(e) => seek(Number(e.target.value))}
              className="h-1 flex-1 cursor-pointer accent-accent disabled:opacity-40"
            />
            <span>{formatTime(duration)}</span>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 text-xs text-muted md:w-1/3">
          {playback.currentBitrateKbps ? (
            <span data-testid="player-bitrate" className="hidden tabular-nums text-faint lg:inline">
              {playback.currentBitrateKbps} kbps
            </span>
          ) : null}
          <select
            aria-label="Audio quality"
            value={String(playback.qualityCap)}
            onChange={(e) => setQualityCap(parseQualityCap(e.target.value))}
            className="hidden h-8 rounded-control border border-line bg-raised px-2 text-xs text-content hover:border-line-strong md:block"
          >
            <option value="auto">Auto</option>
            <option value="64">64 kbps</option>
            <option value="128">128 kbps</option>
            <option value="320">320 kbps</option>
          </select>
          <button
            type="button"
            onClick={() => setQueueOpen((prev) => !prev)}
            aria-label="Queue"
            aria-expanded={queueOpen}
            className={`rounded-control border px-2.5 py-1.5 text-xs font-medium transition-colors ${
              queueOpen
                ? "border-accent bg-accent/15 text-accent"
                : "border-line bg-raised text-content hover:bg-hover"
            }`}
          >
            Queue ({queue.items.length})
          </button>
          <div className="hidden items-center gap-2 md:flex">
            <button
              type="button"
              onClick={toggleMute}
              aria-label={muted || playback.volume === 0 ? "Unmute" : "Mute"}
              className="h-8 w-8 rounded-full text-muted transition-colors hover:text-content"
            >
              {muted || playback.volume === 0 ? "🔇" : "🔊"}
            </button>
            <input
              type="range"
              aria-label="Volume"
              aria-valuetext={`${Math.round(effectiveVolume * 100)}%`}
              min={0}
              max={1}
              step={0.05}
              value={effectiveVolume}
              onChange={(e) => setVolume(Number(e.target.value))}
              className="h-1 w-20 cursor-pointer accent-accent lg:w-24"
            />
          </div>
        </div>
      </footer>
    </>
  );
}
