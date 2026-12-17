"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import type { SongArtistSummary } from "@/lib/api/types";
import { formatDuration } from "@/lib/format";

export interface TrackRowProps {
  indexLabel: string | number;
  title: string;
  explicit?: boolean;
  artists: SongArtistSummary[];
  album?: { id: string; title: string } | null;
  durationMs: number | null;
  isActive: boolean;
  onPlay: () => void;
  liked?: boolean;
  likePending?: boolean;
  onToggleLike?: () => void;
  actions?: ReactNode;
}

export function TrackRow({
  indexLabel,
  title,
  explicit = false,
  artists,
  album,
  durationMs,
  isActive,
  onPlay,
  liked = false,
  likePending = false,
  onToggleLike,
  actions,
}: TrackRowProps) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 transition-colors hover:bg-raised">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        <span className="w-6 shrink-0 text-right text-xs tabular-nums text-muted">
          {indexLabel}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <p
              className={`truncate text-sm font-medium ${
                isActive ? "text-accent" : "text-content"
              }`}
            >
              {title}
            </p>
            {explicit ? (
              <span
                aria-label="Explicit"
                className="shrink-0 rounded-control border border-line-strong px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-muted"
              >
                E
              </span>
            ) : null}
          </div>
          <p className="truncate text-xs text-muted">
            {artists.length > 0 ? (
              artists.map((artist, idx) => (
                <span key={artist.id}>
                  {idx > 0 ? ", " : null}
                  <Link href={`/artists/${artist.id}`} className="hover:text-content hover:underline">
                    {artist.name}
                  </Link>
                </span>
              ))
            ) : (
              <span>Unknown artist</span>
            )}
            {album ? (
              <>
                {" · "}
                <Link href={`/albums/${album.id}`} className="hover:text-content hover:underline">
                  {album.title}
                </Link>
              </>
            ) : null}
          </p>
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2 sm:gap-3">
        <span className="text-xs tabular-nums text-muted">{formatDuration(durationMs)}</span>
        {onToggleLike ? (
          <button
            type="button"
            onClick={onToggleLike}
            disabled={likePending}
            aria-pressed={liked}
            aria-label={liked ? `Unlike ${title}` : `Like ${title}`}
            className={`rounded-control border px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-50 ${
              liked
                ? "border-accent bg-accent/15 text-accent"
                : "border-line bg-surface text-muted hover:border-line-strong hover:text-content"
            }`}
          >
            {liked ? "Liked" : "Like"}
          </button>
        ) : null}
        <Button
          type="button"
          variant={isActive ? "primary" : "secondary"}
          onClick={onPlay}
          aria-label={`Play ${title}`}
          className="h-9 px-4 text-xs"
        >
          {isActive ? "Playing" : "Play"}
        </Button>
        {actions}
      </div>
    </li>
  );
}
