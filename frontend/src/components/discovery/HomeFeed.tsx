"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Button } from "@/components/ui/Button";
import { Cover } from "@/components/ui/Cover";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { ApiRequestError } from "@/lib/api/client";
import { getNewReleases, getTrending } from "@/lib/api/discovery";
import type { NewReleaseAlbum, TrendingSongItem, TrendingWindow } from "@/lib/api/types";
import type { QueueTrack } from "@/lib/player/queue";

const WINDOWS: Array<{ value: TrendingWindow; label: string }> = [
  { value: "1d", label: "Today" },
  { value: "7d", label: "7 days" },
  { value: "30d", label: "30 days" },
];

function formatDuration(durationMs: number | null): string {
  if (!durationMs || durationMs <= 0) return "--:--";
  const totalSeconds = Math.floor(durationMs / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

export function HomeFeed() {
  const { setQueue, currentTrack } = usePlayerContext();
  const [windowValue, setWindowValue] = useState<TrendingWindow>("7d");
  const [trending, setTrending] = useState<TrendingSongItem[]>([]);
  const [releases, setReleases] = useState<NewReleaseAlbum[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadFeed = useCallback(async (selectedWindow: TrendingWindow) => {
    setLoading(true);
    setError(null);
    try {
      const [trendingRes, releasesRes] = await Promise.all([
        getTrending(selectedWindow),
        getNewReleases(10),
      ]);
      setTrending(trendingRes.songs);
      setReleases(releasesRes.items);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Unable to load discovery feed.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadFeed(windowValue);
  }, [loadFeed, windowValue]);

  function handlePlayTrending(startIndex: number) {
    const queueItems: QueueTrack[] = trending.map((song) => ({
      id: song.song_id,
      title: song.title,
      artistName: song.artist_names.join(", ") || "Unknown artist",
      durationMs: song.duration_ms ?? 0,
    }));
    setQueue(queueItems, startIndex);
  }

  if (error) {
    return (
      <div
        role="alert"
        className="flex flex-col items-start gap-3 rounded-card border border-danger bg-surface p-6 text-sm"
      >
        <p className="text-danger">{error}</p>
        <Button onClick={() => void loadFeed(windowValue)}>Try again</Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-10">
      <section aria-labelledby="new-releases-heading">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 id="new-releases-heading" className="font-display text-xl font-semibold">
            New releases
          </h2>
        </div>
        {loading ? (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {Array.from({ length: 5 }, (_, i) => (
              <div key={i} className="rounded-tile bg-surface p-3">
                <Cover />
                <Skeleton className="mt-3 h-3 w-3/4" />
                <Skeleton className="mt-2 h-3 w-1/2" />
              </div>
            ))}
          </div>
        ) : releases.length === 0 ? (
          <EmptyState title="No new releases yet">
            Published albums from artists will appear here.
          </EmptyState>
        ) : (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {releases.map((album) => (
              <Link
                key={album.id}
                href={`/albums/${album.id}`}
                className="group rounded-tile bg-surface p-3 transition-colors hover:bg-raised"
              >
                <Cover />
                <p className="mt-3 truncate text-sm font-semibold text-content">{album.title}</p>
                <p className="mt-0.5 truncate text-xs text-muted">{album.artist.name}</p>
              </Link>
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="trending-heading">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <h2 id="trending-heading" className="font-display text-xl font-semibold">
            Trending songs
          </h2>
          <div className="flex items-center gap-1" role="group" aria-label="Trending window">
            {WINDOWS.map((win) => (
              <button
                key={win.value}
                type="button"
                onClick={() => setWindowValue(win.value)}
                aria-pressed={windowValue === win.value}
                className={`rounded-control px-3 py-1.5 text-xs font-medium transition-colors ${
                  windowValue === win.value
                    ? "bg-accent text-canvas"
                    : "bg-surface text-muted hover:bg-raised hover:text-content"
                }`}
              >
                {win.label}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="flex flex-col gap-2">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-14 w-full" />
            ))}
          </div>
        ) : trending.length === 0 ? (
          <EmptyState title="No trending songs yet">
            Play a song and it will show up here.
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line rounded-card border border-line bg-surface">
            {trending.map((song, index) => {
              const isActive = currentTrack?.id === song.song_id;
              return (
                <li key={song.song_id} className="flex items-center justify-between gap-4 px-4 py-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="w-5 text-right text-xs tabular-nums text-muted">
                      {index + 1}
                    </span>
                    <div className="min-w-0">
                      <p
                        className={`truncate text-sm font-medium ${
                          isActive ? "text-accent" : "text-content"
                        }`}
                      >
                        {song.title}
                      </p>
                      <p className="truncate text-xs text-muted">
                        {song.artist_names.join(", ") || "Unknown artist"}
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-4">
                    <span className="text-xs tabular-nums text-muted">
                      {formatDuration(song.duration_ms)}
                    </span>
                    <Button
                      type="button"
                      variant={isActive ? "primary" : "secondary"}
                      onClick={() => handlePlayTrending(index)}
                      aria-label={`Play ${song.title}`}
                    >
                      {isActive ? "Playing" : "Play"}
                    </Button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
