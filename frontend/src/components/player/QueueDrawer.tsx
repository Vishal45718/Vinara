"use client";

import { useEffect } from "react";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { formatDuration } from "@/lib/format";
import type { PlaybackQualityCap } from "@/lib/player/engine";

function parseQualityCap(value: string): PlaybackQualityCap {
  if (value === "64") return 64;
  if (value === "128") return 128;
  if (value === "320") return 320;
  return "auto";
}

export function QueueDrawer({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { playback, queue, jumpTo, reorderQueue, removeAt, clearQueue, setQualityCap } =
    usePlayerContext();

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <section
      aria-label="Playback queue"
      className="fixed bottom-[calc(var(--player-height)+3.25rem)] right-4 z-30 flex max-h-[65vh] w-[calc(100vw-2rem)] max-w-md flex-col rounded-tile border border-line bg-surface shadow-xl md:bottom-[calc(var(--player-height)+0.75rem)] md:right-6"
    >
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 className="font-display text-base font-semibold text-content">Queue</h2>
          <p className="text-xs text-muted">
            {queue.items.length} {queue.items.length === 1 ? "track" : "tracks"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="ghost"
            disabled={queue.items.length === 0}
            onClick={clearQueue}
            className="h-8 px-3 text-xs"
          >
            Clear queue
          </Button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close queue"
            className="rounded-control px-2.5 py-1.5 text-xs text-muted transition-colors hover:bg-raised hover:text-content"
          >
            Close
          </button>
        </div>
      </div>

      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2 md:hidden">
        <label htmlFor="mobile-queue-quality" className="text-xs font-medium text-muted">
          Quality
        </label>
        <select
          id="mobile-queue-quality"
          aria-label="Queue audio quality"
          value={String(playback.qualityCap)}
          onChange={(e) => setQualityCap(parseQualityCap(e.target.value))}
          className="h-8 rounded-control border border-line bg-raised px-2 text-xs text-content"
        >
          <option value="auto">Auto</option>
          <option value="64">64 kbps</option>
          <option value="128">128 kbps</option>
          <option value="320">320 kbps</option>
        </select>
      </div>

      <div className="flex-1 overflow-y-auto p-3">
        {queue.items.length === 0 ? (
          <EmptyState title="Your queue is empty">
            Play a song, album, or playlist to start listening.
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line">
            {queue.items.map((track, index) => {
              const isCurrent = index === queue.currentIndex;
              return (
                <li
                  key={`${track.id}-${index}`}
                  className={`flex items-center justify-between gap-3 px-2 py-2.5 ${
                    isCurrent ? "bg-raised/60" : ""
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => jumpTo(index)}
                    aria-label={`Play ${track.title} from queue`}
                    className="min-w-0 flex-1 text-left"
                  >
                    <p
                      className={`truncate text-sm font-medium ${
                        isCurrent ? "text-accent" : "text-content"
                      }`}
                    >
                      {track.title}
                    </p>
                    <p className="truncate text-xs text-muted">
                      {isCurrent ? "Now playing · " : ""}
                      {track.artistName ?? "Unknown artist"} · {formatDuration(track.durationMs)}
                    </p>
                  </button>

                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      disabled={index === 0}
                      onClick={() => reorderQueue(index, index - 1)}
                      aria-label={`Move ${track.title} up in queue`}
                      className="rounded-control border border-line bg-surface px-2 py-1 text-xs text-muted transition-colors hover:bg-raised hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      Up
                    </button>
                    <button
                      type="button"
                      disabled={index === queue.items.length - 1}
                      onClick={() => reorderQueue(index, index + 1)}
                      aria-label={`Move ${track.title} down in queue`}
                      className="rounded-control border border-line bg-surface px-2 py-1 text-xs text-muted transition-colors hover:bg-raised hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      Down
                    </button>
                    <button
                      type="button"
                      onClick={() => removeAt(index)}
                      aria-label={`Remove ${track.title} from queue`}
                      className="rounded-control border border-line bg-surface px-2 py-1 text-xs text-danger transition-colors hover:bg-raised"
                    >
                      Remove
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
