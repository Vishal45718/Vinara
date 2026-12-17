"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Button } from "@/components/ui/Button";
import { Cover } from "@/components/ui/Cover";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { Skeleton } from "@/components/ui/Skeleton";
import { ApiRequestError } from "@/lib/api/client";
import { searchCatalog } from "@/lib/api/search";
import type {
  AlbumSearchHit,
  ArtistSearchHit,
  SearchType,
  SongSearchHit,
} from "@/lib/api/types";
import type { QueueTrack } from "@/lib/player/queue";

const SEARCH_TYPES: Array<{ value: SearchType; label: string }> = [
  { value: "all", label: "All" },
  { value: "songs", label: "Songs" },
  { value: "artists", label: "Artists" },
  { value: "albums", label: "Albums" },
];

const PAGE_SIZE = 20;

function formatDuration(durationMs: number | null): string {
  if (!durationMs || durationMs <= 0) return "--:--";
  const totalSeconds = Math.floor(durationMs / 1000);
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${seconds.toString().padStart(2, "0")}`;
}

export function SearchView() {
  const { setQueue, currentTrack } = usePlayerContext();
  const [queryInput, setQueryInput] = useState("");
  const [activeQuery, setActiveQuery] = useState("");
  const [searchType, setSearchType] = useState<SearchType>("all");
  const [songs, setSongs] = useState<SongSearchHit[]>([]);
  const [artists, setArtists] = useState<ArtistSearchHit[]>([]);
  const [albums, setAlbums] = useState<AlbumSearchHit[]>([]);
  const [offset, setOffset] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runSearch = useCallback(
    async (q: string, type: SearchType, nextOffset: number, append: boolean) => {
      const trimmed = q.trim();
      if (!trimmed) {
        setSongs([]);
        setArtists([]);
        setAlbums([]);
        setHasMore(false);
        setError(null);
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const res = await searchCatalog({
          q: trimmed,
          type,
          limit: PAGE_SIZE,
          offset: nextOffset,
        });
        setSongs((prev) => (append ? [...prev, ...res.songs] : res.songs));
        setArtists((prev) => (append ? [...prev, ...res.artists] : res.artists));
        setAlbums((prev) => (append ? [...prev, ...res.albums] : res.albums));
        setOffset(nextOffset);
        setHasMore(
          res.songs.length === PAGE_SIZE ||
            res.artists.length === PAGE_SIZE ||
            res.albums.length === PAGE_SIZE,
        );
      } catch (err) {
        setError(err instanceof ApiRequestError ? err.message : "Unable to search right now.");
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setActiveQuery(queryInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [queryInput]);

  useEffect(() => {
    void runSearch(activeQuery, searchType, 0, false);
  }, [activeQuery, searchType, runSearch]);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = queryInput.trim();
    setActiveQuery(trimmed);
    void runSearch(trimmed, searchType, 0, false);
  }

  function handlePlaySong(startIndex: number) {
    const queueItems: QueueTrack[] = songs.map((song) => ({
      id: song.id,
      title: song.title,
      artistName: song.artist_names.join(", ") || "Unknown artist",
      durationMs: song.duration_ms ?? 0,
    }));
    setQueue(queueItems, startIndex);
  }

  const hasResults = songs.length > 0 || artists.length > 0 || albums.length > 0;

  return (
    <div className="flex flex-col gap-6">
      <form role="search" onSubmit={handleSubmit} className="flex max-w-xl items-end gap-3">
        <div className="flex-1">
          <Input
            id="q"
            name="q"
            label="Songs, artists, albums"
            placeholder="What do you want to hear?"
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
          />
        </div>
        <Button type="submit">Search</Button>
      </form>

      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Search type">
        {SEARCH_TYPES.map((item) => (
          <button
            key={item.value}
            type="button"
            onClick={() => setSearchType(item.value)}
            aria-pressed={searchType === item.value}
            className={`rounded-control px-3 py-1.5 text-xs font-medium transition-colors ${
              searchType === item.value
                ? "bg-accent text-canvas"
                : "bg-surface text-muted hover:bg-raised hover:text-content"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {error ? (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-card border border-danger bg-surface p-6 text-sm"
        >
          <p className="text-danger">{error}</p>
          <Button onClick={() => void runSearch(activeQuery, searchType, offset, false)}>
            Try again
          </Button>
        </div>
      ) : !activeQuery ? (
        <EmptyState title="Start typing to search">
          Search across songs, artists, and albums.
        </EmptyState>
      ) : loading && !hasResults ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 4 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      ) : !hasResults ? (
        <EmptyState title={`No results for "${activeQuery}"`}>
          Try a different keyword or switch the filter above.
        </EmptyState>
      ) : (
        <div className="flex flex-col gap-8">
          {songs.length > 0 ? (
            <section aria-labelledby="search-songs-heading">
              <h2 id="search-songs-heading" className="mb-3 font-display text-lg font-semibold">
                Songs
              </h2>
              <ul className="flex flex-col divide-y divide-line rounded-card border border-line bg-surface">
                {songs.map((song, index) => {
                  const isActive = currentTrack?.id === song.id;
                  return (
                    <li key={song.id} className="flex items-center justify-between gap-4 px-4 py-3">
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
                      <div className="flex shrink-0 items-center gap-4">
                        <span className="text-xs tabular-nums text-muted">
                          {formatDuration(song.duration_ms)}
                        </span>
                        <Button
                          type="button"
                          variant={isActive ? "primary" : "secondary"}
                          onClick={() => handlePlaySong(index)}
                          aria-label={`Play ${song.title}`}
                        >
                          {isActive ? "Playing" : "Play"}
                        </Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          ) : null}

          {artists.length > 0 ? (
            <section aria-labelledby="search-artists-heading">
              <h2 id="search-artists-heading" className="mb-3 font-display text-lg font-semibold">
                Artists
              </h2>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
                {artists.map((artist) => (
                  <Link
                    key={artist.id}
                    href={`/artists/${artist.id}`}
                    className="rounded-tile bg-surface p-3 transition-colors hover:bg-raised"
                  >
                    <Cover />
                    <p className="mt-3 truncate text-sm font-semibold text-content">{artist.name}</p>
                    <p className="mt-0.5 truncate text-xs text-muted">Artist</p>
                  </Link>
                ))}
              </div>
            </section>
          ) : null}

          {albums.length > 0 ? (
            <section aria-labelledby="search-albums-heading">
              <h2 id="search-albums-heading" className="mb-3 font-display text-lg font-semibold">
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
                    <p className="mt-0.5 truncate text-xs text-muted">{album.artist_name}</p>
                  </Link>
                ))}
              </div>
            </section>
          ) : null}

          {hasMore ? (
            <div>
              <Button
                type="button"
                variant="secondary"
                disabled={loading}
                onClick={() => void runSearch(activeQuery, searchType, offset + PAGE_SIZE, true)}
              >
                {loading ? "Loading..." : "Load more"}
              </Button>
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}
