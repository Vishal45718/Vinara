"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import {
  followArtist,
  getArtist,
  getArtistSongs,
  getArtistTopSongs,
  listFollowedArtists,
  unfollowArtist,
} from "@/lib/api/artists";
import { ApiRequestError } from "@/lib/api/client";
import type { ArtistPublicRead, SongPublicRead } from "@/lib/api/types";
import type { QueueTrack } from "@/lib/player/queue";

function toQueueTracks(songs: SongPublicRead[]): QueueTrack[] {
  return songs.map((song) => ({
    id: song.id,
    title: song.title,
    artistName: song.artists.map((a) => a.name).join(", ") || "Unknown artist",
    durationMs: song.duration_ms ?? 0,
  }));
}

export function ArtistDetailView({ artistId }: { artistId: string }) {
  const { status } = useSession();
  const { setQueue, currentTrack } = usePlayerContext();

  const [artist, setArtist] = useState<ArtistPublicRead | null>(null);
  const [topSongs, setTopSongs] = useState<SongPublicRead[]>([]);
  const [songs, setSongs] = useState<SongPublicRead[]>([]);
  const [songsCursor, setSongsCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [isFollowed, setIsFollowed] = useState(false);
  const [followers, setFollowers] = useState(0);
  const [followPending, setFollowPending] = useState(false);
  const userToggledFollowRef = useRef(false);

  const [toast, setToast] = useState<{ tone: ToastTone; message: string } | null>(null);
  const { isLiked, seedLikedSongs, toggleLike, pendingIds } = useLikedSongs(setToast);

  const loadArtist = useCallback(async () => {
    setLoading(true);
    setError(null);
    setNotFound(false);
    userToggledFollowRef.current = false;

    try {
      const [profile, topRes, songsRes] = await Promise.all([
        getArtist(artistId),
        getArtistTopSongs(artistId, 10),
        getArtistSongs(artistId, { limit: 20 }),
      ]);
      setArtist(profile);
      setIsFollowed(profile.is_followed);
      setFollowers(profile.followers);
      setTopSongs(topRes.items);
      setSongs(songsRes.items);
      setSongsCursor(songsRes.next_cursor);
      seedLikedSongs([...topRes.items, ...songsRes.items]);
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 404) {
        setNotFound(true);
      } else {
        setError(err instanceof ApiRequestError ? err.message : "Unable to load artist.");
      }
    } finally {
      setLoading(false);
    }
  }, [artistId, seedLikedSongs]);

  useEffect(() => {
    void loadArtist();
  }, [loadArtist]);

  useEffect(() => {
    if (status !== "authenticated") return;
    let cancelled = false;
    void (async () => {
      try {
        const following = await listFollowedArtists({ limit: 100 });
        if (cancelled || userToggledFollowRef.current) return;
        const matched = following.items.some((item) => item.artist_id === artistId);
        if (matched) {
          setIsFollowed(true);
        }
      } catch {
        // Best-effort sync for environments where public GET /artists/{id} omits viewer follow state.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [artistId, status]);

  async function handleToggleFollow() {
    if (status !== "authenticated") {
      setToast({ tone: "neutral", message: "Log in to follow artists." });
      return;
    }
    if (followPending) return;

    const prevFollowed = isFollowed;
    const prevFollowers = followers;
    const nextFollowed = !prevFollowed;
    const nextFollowers = Math.max(0, prevFollowers + (nextFollowed ? 1 : -1));

    userToggledFollowRef.current = true;
    setIsFollowed(nextFollowed);
    setFollowers(nextFollowers);
    setFollowPending(true);

    try {
      if (nextFollowed) {
        await followArtist(artistId);
      } else {
        await unfollowArtist(artistId);
      }
    } catch (err) {
      setIsFollowed(prevFollowed);
      setFollowers(prevFollowers);
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to update follow status.",
      });
    } finally {
      setFollowPending(false);
    }
  }

  async function handleLoadMoreSongs() {
    if (!songsCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const nextPage = await getArtistSongs(artistId, { limit: 20, cursor: songsCursor });
      setSongs((prev) => [...prev, ...nextPage.items]);
      setSongsCursor(nextPage.next_cursor);
      seedLikedSongs(nextPage.items);
    } catch (err) {
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to load more songs.",
      });
    } finally {
      setLoadingMore(false);
    }
  }

  const albums = useMemo(() => {
    const map = new Map<string, { id: string; title: string }>();
    for (const song of [...topSongs, ...songs]) {
      if (song.album && !map.has(song.album.id)) {
        map.set(song.album.id, { id: song.album.id, title: song.album.title });
      }
    }
    return Array.from(map.values());
  }, [songs, topSongs]);

  if (loading) {
    return (
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-end">
          <Skeleton className="h-32 w-32 rounded-full md:h-44 md:w-44" />
          <div className="flex-1 space-y-3">
            <Skeleton className="h-4 w-20" />
            <Skeleton className="h-10 w-64" />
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
        title="Artist not found"
        message="This artist does not exist or is no longer available."
      />
    );
  }

  if (error || !artist) {
    return (
      <div
        role="alert"
        className="flex flex-col items-start gap-3 rounded-tile border border-danger bg-surface p-6 text-sm"
      >
        <p className="text-danger">{error ?? "Unable to load artist."}</p>
        <Button onClick={() => void loadArtist()}>Try again</Button>
      </div>
    );
  }

  const playableSongs = topSongs.length > 0 ? topSongs : songs;

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <Cover rounded="full" className="h-32 w-32 shrink-0 md:h-44 md:w-44" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-sm text-muted">
            <span>Artist</span>
            {artist.is_verified ? (
              <span className="rounded-control border border-accent bg-accent/15 px-2 py-0.5 text-xs font-medium text-accent">
                Verified
              </span>
            ) : null}
          </div>
          <h1 className="mt-1 font-display text-3xl font-bold tracking-tight md:text-5xl">
            {artist.name}
          </h1>
          <p className="mt-2 text-sm text-muted">
            <span data-testid="artist-followers" className="tabular-nums">
              {followers}
            </span>{" "}
            {followers === 1 ? "follower" : "followers"}
          </p>
          {artist.bio ? <p className="mt-3 max-w-2xl text-sm text-muted">{artist.bio}</p> : null}
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button
              type="button"
              disabled={playableSongs.length === 0}
              onClick={() => setQueue(toQueueTracks(playableSongs), 0)}
            >
              Play top songs
            </Button>
            <Button
              type="button"
              variant={isFollowed ? "primary" : "secondary"}
              disabled={followPending}
              aria-pressed={isFollowed}
              onClick={() => void handleToggleFollow()}
            >
              {isFollowed ? "Following" : "Follow"}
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

      <section aria-labelledby="artist-top-songs-heading">
        <h2 id="artist-top-songs-heading" className="mb-4 font-display text-xl font-semibold">
          Popular
        </h2>
        {topSongs.length === 0 ? (
          <EmptyState title="No popular songs yet">
            Published tracks from {artist.name} will appear here once streamed.
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line rounded-tile border border-line bg-surface">
            {topSongs.map((song, index) => (
              <TrackRow
                key={song.id}
                indexLabel={index + 1}
                title={song.title}
                explicit={song.explicit}
                artists={song.artists}
                album={song.album}
                durationMs={song.duration_ms}
                isActive={currentTrack?.id === song.id}
                onPlay={() => setQueue(toQueueTracks(topSongs), index)}
                liked={isLiked(song.id, song.liked)}
                likePending={Boolean(pendingIds[song.id])}
                onToggleLike={() => void toggleLike(song.id, song.liked)}
              />
            ))}
          </ul>
        )}
      </section>

      {albums.length > 0 ? (
        <section aria-labelledby="artist-albums-heading">
          <h2 id="artist-albums-heading" className="mb-4 font-display text-xl font-semibold">
            Albums
          </h2>
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {albums.map((album) => (
              <Link
                key={album.id}
                href={`/albums/${album.id}`}
                className="rounded-tile bg-surface p-3 transition-colors hover:bg-raised"
              >
                <Cover />
                <p className="mt-3 truncate text-sm font-semibold text-content">{album.title}</p>
                <p className="mt-0.5 truncate text-xs text-muted">{artist.name}</p>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      <section aria-labelledby="artist-discography-heading">
        <h2 id="artist-discography-heading" className="mb-4 font-display text-xl font-semibold">
          All songs
        </h2>
        {songs.length === 0 ? (
          <EmptyState title="No released songs yet">
            Ready tracks credited to {artist.name} will appear here.
          </EmptyState>
        ) : (
          <div className="flex flex-col gap-4">
            <ul className="flex flex-col divide-y divide-line rounded-tile border border-line bg-surface">
              {songs.map((song, index) => (
                <TrackRow
                  key={song.id}
                  indexLabel={index + 1}
                  title={song.title}
                  explicit={song.explicit}
                  artists={song.artists}
                  album={song.album}
                  durationMs={song.duration_ms}
                  isActive={currentTrack?.id === song.id}
                  onPlay={() => setQueue(toQueueTracks(songs), index)}
                  liked={isLiked(song.id, song.liked)}
                  likePending={Boolean(pendingIds[song.id])}
                  onToggleLike={() => void toggleLike(song.id, song.liked)}
                />
              ))}
            </ul>
            {songsCursor ? (
              <div>
                <Button
                  type="button"
                  variant="secondary"
                  disabled={loadingMore}
                  onClick={() => void handleLoadMoreSongs()}
                >
                  {loadingMore ? "Loading..." : "Load more"}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      </section>
    </div>
  );
}
