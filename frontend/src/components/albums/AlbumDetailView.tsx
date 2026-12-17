"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { NotFoundState } from "@/components/catalogue/NotFoundState";
import { TrackRow } from "@/components/catalogue/TrackRow";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Button } from "@/components/ui/Button";
import { Cover } from "@/components/ui/Cover";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { Toast, type ToastTone } from "@/components/ui/Toast";
import { useLikedSongs } from "@/hooks/useLikedSongs";
import { useSession } from "@/hooks/useSession";
import { getArtist } from "@/lib/api/artists";
import { getAlbum, getRelatedAlbums } from "@/lib/api/catalogue";
import { ApiRequestError } from "@/lib/api/client";
import type { AlbumPublicRead, AlbumSongRead, NewReleaseAlbum } from "@/lib/api/types";
import { formatAlbumType } from "@/lib/format";
import type { QueueTrack } from "@/lib/player/queue";

function albumSongsToQueue(songs: AlbumSongRead[]): QueueTrack[] {
  return songs.map((song) => ({
    id: song.id,
    title: song.title,
    artistName: song.artists.map((a) => a.name).join(", ") || "Unknown artist",
    durationMs: song.duration_ms ?? 0,
  }));
}

export function AlbumDetailView({ albumId }: { albumId: string }) {
  const { status } = useSession();
  const { setQueue, currentTrack } = usePlayerContext();

  const [album, setAlbum] = useState<AlbumPublicRead | null>(null);
  const [artistName, setArtistName] = useState<string>("Artist");
  const [related, setRelated] = useState<NewReleaseAlbum[]>([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<{ tone: ToastTone; message: string } | null>(null);

  const { isLiked, seedLikedSongs, toggleLike, pendingIds } = useLikedSongs(setToast);

  const loadAlbum = useCallback(async () => {
    setLoading(true);
    setError(null);
    setNotFound(false);

    try {
      const albumData = await getAlbum(albumId);
      setAlbum(albumData);
      seedLikedSongs(albumData.songs);

      const primaryCredit =
        albumData.songs[0]?.artists.find((a) => a.id === albumData.artist_id) ??
        albumData.songs[0]?.artists[0];
      if (primaryCredit) {
        setArtistName(primaryCredit.name);
      }

      const [artistProfile, relatedRes] = await Promise.all([
        getArtist(albumData.artist_id).catch(() => null),
        getRelatedAlbums(albumId, 10).catch(() => ({ items: [] })),
      ]);
      if (artistProfile) {
        setArtistName(artistProfile.name);
      }
      setRelated(relatedRes.items);
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 404) {
        setNotFound(true);
      } else {
        setError(err instanceof ApiRequestError ? err.message : "Unable to load album.");
      }
    } finally {
      setLoading(false);
    }
  }, [albumId, seedLikedSongs]);

  useEffect(() => {
    void loadAlbum();
  }, [loadAlbum]);

  const discGroups = useMemo(() => {
    if (!album) return [];
    const groups = new Map<number, Array<{ song: AlbumSongRead; globalIndex: number }>>();
    album.songs.forEach((song, globalIndex) => {
      const disc = song.disc_number || 1;
      const list = groups.get(disc) ?? [];
      list.push({ song, globalIndex });
      groups.set(disc, list);
    });
    return Array.from(groups.entries()).sort(([a], [b]) => a - b);
  }, [album]);

  if (loading) {
    return (
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-end">
          <Skeleton className="h-36 w-36 rounded-tile md:h-48 md:w-48" />
          <div className="flex-1 space-y-3">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-10 w-72" />
            <Skeleton className="h-4 w-48" />
          </div>
        </div>
        <div className="flex flex-col gap-2">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      </div>
    );
  }

  if (notFound) {
    return (
      <NotFoundState
        title="Album not found"
        message="This album does not exist or has no available release."
      />
    );
  }

  if (error || !album) {
    return (
      <div
        role="alert"
        className="flex flex-col items-start gap-3 rounded-tile border border-danger bg-surface p-6 text-sm"
      >
        <p className="text-danger">{error ?? "Unable to load album."}</p>
        <Button onClick={() => void loadAlbum()}>Try again</Button>
      </div>
    );
  }

  const queueTracks = albumSongsToQueue(album.songs);
  const showDiscHeaders = discGroups.length > 1;

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <Cover className="h-36 w-36 shrink-0 md:h-48 md:w-48" />
        <div className="min-w-0 flex-1">
          <p className="text-sm text-muted">{formatAlbumType(album.album_type)}</p>
          <h1 className="mt-1 font-display text-3xl font-bold tracking-tight md:text-5xl">
            {album.title}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
            <Link
              href={`/artists/${album.artist_id}`}
              className="font-medium text-content hover:underline"
            >
              {artistName}
            </Link>
            {album.release_date ? <span>· {album.release_date}</span> : null}
            <span>
              · {album.songs.length} {album.songs.length === 1 ? "track" : "tracks"}
            </span>
          </div>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button
              type="button"
              disabled={album.songs.length === 0}
              onClick={() => setQueue(queueTracks, 0)}
            >
              Play album
            </Button>
          </div>
        </div>
      </header>

      {toast ? (
        <Toast
          message={toast.message}
          tone={toast.tone}
          onDismiss={() => setToast(null)}
          action={
            status !== "authenticated" && toast.tone === "neutral" ? (
              <Link
                href="/login"
                className="rounded-control bg-accent px-3 py-1 text-xs font-semibold text-on-accent"
              >
                Log in
              </Link>
            ) : null
          }
        />
      ) : null}

      <section aria-labelledby="album-tracks-heading">
        <h2 id="album-tracks-heading" className="mb-4 font-display text-xl font-semibold">
          Tracks
        </h2>
        {album.songs.length === 0 ? (
          <EmptyState title="No tracks available">
            Ready tracks for this release will appear here.
          </EmptyState>
        ) : (
          <div className="flex flex-col gap-6">
            {discGroups.map(([discNumber, entries]) => (
              <div key={discNumber} className="flex flex-col gap-2">
                {showDiscHeaders ? (
                  <h3 className="text-sm font-semibold text-muted">Disc {discNumber}</h3>
                ) : null}
                <ul className="flex flex-col divide-y divide-line rounded-tile border border-line bg-surface">
                  {entries.map(({ song, globalIndex }) => (
                    <TrackRow
                      key={song.id}
                      indexLabel={song.track_number ?? globalIndex + 1}
                      title={song.title}
                      explicit={song.explicit}
                      artists={song.artists}
                      durationMs={song.duration_ms}
                      isActive={currentTrack?.id === song.id}
                      onPlay={() => setQueue(queueTracks, globalIndex)}
                      liked={isLiked(song.id, song.liked)}
                      likePending={Boolean(pendingIds[song.id])}
                      onToggleLike={() => void toggleLike(song.id, song.liked)}
                    />
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>

      {related.length > 0 ? (
        <section aria-labelledby="related-albums-heading">
          <h2 id="related-albums-heading" className="mb-4 font-display text-xl font-semibold">
            More by {artistName}
          </h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {related.map((rel) => (
              <Link
                key={rel.id}
                href={`/albums/${rel.id}`}
                className="rounded-tile bg-surface p-3 transition-colors hover:bg-raised"
              >
                <Cover />
                <p className="mt-3 truncate text-sm font-semibold text-content">{rel.title}</p>
                <p className="mt-0.5 truncate text-xs text-muted">
                  {formatAlbumType(rel.album_type)}
                  {rel.release_date ? ` · ${rel.release_date.slice(0, 4)}` : ""}
                </p>
              </Link>
            ))}
          </div>
        </section>
      ) : null}
    </div>
  );
}
