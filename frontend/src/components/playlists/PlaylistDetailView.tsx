"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { NotFoundState } from "@/components/catalogue/NotFoundState";
import { TrackRow } from "@/components/catalogue/TrackRow";
import { usePlayerContext } from "@/components/player/PlayerProvider";
import { Button } from "@/components/ui/Button";
import { Cover } from "@/components/ui/Cover";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { Skeleton } from "@/components/ui/Skeleton";
import { Toast, type ToastTone } from "@/components/ui/Toast";
import { useLikedSongs } from "@/hooks/useLikedSongs";
import { useSession } from "@/hooks/useSession";
import { getSong } from "@/lib/api/catalogue";
import { ApiRequestError } from "@/lib/api/client";
import {
  addSongToPlaylist,
  deletePlaylist,
  getPlaylist,
  listMyPlaylists,
  moveSongInPlaylist,
  removeSongFromPlaylist,
  replacePlaylist,
} from "@/lib/api/playlists";
import { searchCatalog } from "@/lib/api/search";
import type {
  PlaylistDetailRead,
  PlaylistSongEntry,
  PlaylistVisibility,
  SongPublicRead,
  SongSearchHit,
} from "@/lib/api/types";
import { formatDuration, reorderItems } from "@/lib/format";
import type { QueueTrack } from "@/lib/player/queue";

const VISIBILITY_LABELS: Record<PlaylistVisibility, string> = {
  private: "Private",
  unlisted: "Unlisted",
  public: "Public",
};

interface HydratedPlaylistTrack {
  entry: PlaylistSongEntry;
  song: SongPublicRead | null;
}

function toQueueTracks(tracks: HydratedPlaylistTrack[]): QueueTrack[] {
  return tracks.map(({ entry, song }) => ({
    id: entry.song_id,
    title: song?.title ?? `Track ${entry.position + 1}`,
    artistName: song?.artists.map((a) => a.name).join(", ") || "Unknown artist",
    durationMs: song?.duration_ms ?? 0,
  }));
}

async function checkIsPlaylistOwner(playlist: PlaylistDetailRead): Promise<boolean> {
  if (playlist.visibility === "private") {
    return true;
  }
  let cursor: string | null = null;
  for (let pageIndex = 0; pageIndex < 5; pageIndex += 1) {
    const page = await listMyPlaylists({ limit: 100, cursor });
    if (page.items.some((item) => item.id === playlist.id)) {
      return true;
    }
    if (!page.next_cursor) {
      return false;
    }
    cursor = page.next_cursor;
  }
  return false;
}

export function PlaylistDetailView({ playlistId }: { playlistId: string }) {
  const router = useRouter();
  const { status } = useSession();
  const { setQueue, currentTrack } = usePlayerContext();

  const [playlist, setPlaylist] = useState<PlaylistDetailRead | null>(null);
  const [tracks, setTracks] = useState<HydratedPlaylistTrack[]>([]);
  const [isOwner, setIsOwner] = useState(false);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editOpen, setEditOpen] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editVisibility, setEditVisibility] = useState<PlaylistVisibility>("private");
  const [editError, setEditError] = useState<string | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);

  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const [songQuery, setSongQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SongSearchHit[]>([]);
  const [searchingSongs, setSearchingSongs] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [addingSongId, setAddingSongId] = useState<string | null>(null);
  const [mutatingSongId, setMutatingSongId] = useState<string | null>(null);

  const [toast, setToast] = useState<{ tone: ToastTone; message: string } | null>(null);
  const { isLiked, seedLikedSongs, toggleLike, pendingIds } = useLikedSongs(setToast);

  const loadPlaylist = useCallback(async () => {
    setLoading(true);
    setError(null);
    setNotFound(false);

    try {
      const data = await getPlaylist(playlistId);
      setPlaylist(data);

      const songDetails = await Promise.all(
        data.songs.map((entry) => getSong(entry.song_id).catch(() => null)),
      );
      const hydrated = data.songs.map((entry, idx) => ({
        entry,
        song: songDetails[idx] ?? null,
      }));
      setTracks(hydrated);
      seedLikedSongs(
        hydrated
          .map((item) => item.song)
          .filter((song): song is SongPublicRead => song !== null),
      );
    } catch (err) {
      if (err instanceof ApiRequestError && err.status === 404) {
        setNotFound(true);
      } else {
        setError(err instanceof ApiRequestError ? err.message : "Unable to load playlist.");
      }
    } finally {
      setLoading(false);
    }
  }, [playlistId, seedLikedSongs]);

  useEffect(() => {
    void loadPlaylist();
  }, [loadPlaylist]);

  useEffect(() => {
    if (!playlist || status !== "authenticated") {
      if (status === "unauthenticated") {
        setIsOwner(false);
      }
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const owned = await checkIsPlaylistOwner(playlist);
        if (!cancelled) {
          setIsOwner(owned);
        }
      } catch {
        if (!cancelled) {
          setIsOwner(playlist.visibility === "private");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [playlist, status]);

  const existingSongIds = useMemo(() => new Set(tracks.map((item) => item.entry.song_id)), [tracks]);

  function openEditDialog() {
    if (!playlist) return;
    setEditName(playlist.name);
    setEditDescription(playlist.description ?? "");
    setEditVisibility(playlist.visibility);
    setEditError(null);
    setEditOpen(true);
  }

  async function handleSaveDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!playlist) return;
    const trimmedName = editName.trim();
    if (!trimmedName) {
      setEditError("Playlist name is required.");
      return;
    }
    if (trimmedName.length > 100) {
      setEditError("Playlist name must be 100 characters or fewer.");
      return;
    }
    if (editDescription.length > 1000) {
      setEditError("Description must be 1000 characters or fewer.");
      return;
    }

    setSavingEdit(true);
    setEditError(null);
    try {
      const updated = await replacePlaylist(playlist.id, {
        name: trimmedName,
        description: editDescription.trim() ? editDescription.trim() : null,
        visibility: editVisibility,
      });
      setPlaylist((prev) => (prev ? { ...prev, ...updated } : null));
      setEditOpen(false);
      setToast({ tone: "accent", message: "Playlist updated." });
    } catch (err) {
      setEditError(err instanceof ApiRequestError ? err.message : "Unable to update playlist.");
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleDeletePlaylist() {
    if (!playlist || deleting) return;
    setDeleting(true);
    try {
      await deletePlaylist(playlist.id);
      router.push("/playlists");
    } catch (err) {
      setDeleteOpen(false);
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to delete playlist.",
      });
    } finally {
      setDeleting(false);
    }
  }

  async function handleSearchSongs(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = songQuery.trim();
    if (!trimmed) {
      setSearchResults([]);
      setSearchError(null);
      return;
    }

    setSearchingSongs(true);
    setSearchError(null);
    try {
      const res = await searchCatalog({ q: trimmed, type: "songs", limit: 8, offset: 0 });
      setSearchResults(res.songs);
    } catch (err) {
      setSearchError(err instanceof ApiRequestError ? err.message : "Unable to search songs.");
    } finally {
      setSearchingSongs(false);
    }
  }

  async function handleAddSong(hit: SongSearchHit) {
    if (!playlist || addingSongId) return;
    setAddingSongId(hit.id);
    try {
      const entry = await addSongToPlaylist(playlist.id, { song_id: hit.id });
      const song = await getSong(hit.id).catch(() => null);
      if (song) {
        seedLikedSongs([song]);
      }
      setTracks((prev) => [...prev, { entry, song }]);
      setToast({ tone: "accent", message: `Added "${hit.title}" to playlist.` });
    } catch (err) {
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to add song.",
      });
    } finally {
      setAddingSongId(null);
    }
  }

  async function handleMoveTrack(fromIndex: number, toIndex: number) {
    if (!playlist || mutatingSongId) return;
    const target = tracks[fromIndex];
    if (!target || toIndex < 0 || toIndex >= tracks.length || fromIndex === toIndex) return;

    const previousTracks = tracks;
    const optimistic = reorderItems(tracks, fromIndex, toIndex).map((item, idx) => ({
      ...item,
      entry: { ...item.entry, position: idx },
    }));

    setTracks(optimistic);
    setMutatingSongId(target.entry.song_id);

    try {
      await moveSongInPlaylist(playlist.id, target.entry.song_id, { position: toIndex });
    } catch (err) {
      setTracks(previousTracks);
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to reorder playlist.",
      });
    } finally {
      setMutatingSongId(null);
    }
  }

  async function handleRemoveTrack(songId: string) {
    if (!playlist || mutatingSongId) return;
    const previousTracks = tracks;
    const optimistic = tracks
      .filter((item) => item.entry.song_id !== songId)
      .map((item, idx) => ({
        ...item,
        entry: { ...item.entry, position: idx },
      }));

    setTracks(optimistic);
    setMutatingSongId(songId);

    try {
      await removeSongFromPlaylist(playlist.id, songId);
      setToast({ tone: "neutral", message: "Removed track from playlist." });
    } catch (err) {
      setTracks(previousTracks);
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to remove track.",
      });
    } finally {
      setMutatingSongId(null);
    }
  }

  if (loading) {
    return (
      <div className="flex flex-col gap-8">
        <div className="flex flex-col gap-6 sm:flex-row sm:items-end">
          <Skeleton className="h-36 w-36 rounded-tile md:h-48 md:w-48" />
          <div className="flex-1 space-y-3">
            <Skeleton className="h-4 w-24" />
            <Skeleton className="h-10 w-72" />
            <Skeleton className="h-4 w-56" />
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
        title="Playlist not found"
        message="This playlist does not exist or is private."
      />
    );
  }

  if (error || !playlist) {
    return (
      <div
        role="alert"
        className="flex flex-col items-start gap-3 rounded-tile border border-danger bg-surface p-6 text-sm"
      >
        <p className="text-danger">{error ?? "Unable to load playlist."}</p>
        <Button onClick={() => void loadPlaylist()}>Try again</Button>
      </div>
    );
  }

  const queueTracks = toQueueTracks(tracks);

  return (
    <div className="flex flex-col gap-10">
      <header className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <Cover className="h-36 w-36 shrink-0 md:h-48 md:w-48" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 text-sm text-muted">
            <span>Playlist</span>
            <span className="rounded-control border border-line-strong px-2 py-0.5 text-xs font-medium text-content">
              {VISIBILITY_LABELS[playlist.visibility]}
            </span>
          </div>
          <h1 className="mt-1 font-display text-3xl font-bold tracking-tight md:text-5xl">
            {playlist.name}
          </h1>
          {playlist.description ? (
            <p className="mt-3 max-w-2xl text-sm text-muted">{playlist.description}</p>
          ) : null}
          <p className="mt-2 text-sm text-muted">
            {tracks.length} {tracks.length === 1 ? "song" : "songs"}
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button
              type="button"
              disabled={tracks.length === 0}
              onClick={() => setQueue(queueTracks, 0)}
            >
              Play playlist
            </Button>
            {isOwner ? (
              <>
                <Button type="button" variant="secondary" onClick={openEditDialog}>
                  Edit details
                </Button>
                <Button type="button" variant="ghost" onClick={() => setDeleteOpen(true)}>
                  Delete playlist
                </Button>
              </>
            ) : null}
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

      <section aria-labelledby="playlist-tracks-heading">
        <h2 id="playlist-tracks-heading" className="mb-4 font-display text-xl font-semibold">
          Songs
        </h2>
        {tracks.length === 0 ? (
          <EmptyState title="This playlist is empty">
            {isOwner
              ? "Search for songs below to start building this playlist."
              : "No songs have been added to this playlist yet."}
          </EmptyState>
        ) : (
          <ul className="flex flex-col divide-y divide-line rounded-tile border border-line bg-surface">
            {tracks.map(({ entry, song }, index) => {
              const title = song?.title ?? `Track ${index + 1}`;
              const isMutating = mutatingSongId === entry.song_id;
              return (
                <TrackRow
                  key={entry.song_id}
                  indexLabel={index + 1}
                  title={title}
                  explicit={song?.explicit ?? false}
                  artists={song?.artists ?? []}
                  album={song?.album ?? null}
                  durationMs={song?.duration_ms ?? null}
                  isActive={currentTrack?.id === entry.song_id}
                  onPlay={() => setQueue(queueTracks, index)}
                  liked={isLiked(entry.song_id, song?.liked ?? false)}
                  likePending={Boolean(pendingIds[entry.song_id])}
                  onToggleLike={() => void toggleLike(entry.song_id, song?.liked ?? false)}
                  actions={
                    isOwner ? (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={index === 0 || isMutating}
                          onClick={() => void handleMoveTrack(index, index - 1)}
                          aria-label={`Move ${title} up`}
                          className="rounded-control border border-line bg-surface px-2.5 py-1.5 text-xs text-muted transition-colors hover:bg-raised hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          Up
                        </button>
                        <button
                          type="button"
                          disabled={index === tracks.length - 1 || isMutating}
                          onClick={() => void handleMoveTrack(index, index + 1)}
                          aria-label={`Move ${title} down`}
                          className="rounded-control border border-line bg-surface px-2.5 py-1.5 text-xs text-muted transition-colors hover:bg-raised hover:text-content disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          Down
                        </button>
                        <button
                          type="button"
                          disabled={isMutating}
                          onClick={() => void handleRemoveTrack(entry.song_id)}
                          aria-label={`Remove ${title}`}
                          className="rounded-control border border-line bg-surface px-2.5 py-1.5 text-xs text-danger transition-colors hover:bg-raised disabled:cursor-not-allowed disabled:opacity-40"
                        >
                          Remove
                        </button>
                      </div>
                    ) : null
                  }
                />
              );
            })}
          </ul>
        )}
      </section>

      {isOwner ? (
        <section
          aria-labelledby="playlist-add-songs-heading"
          className="rounded-tile border border-line bg-surface p-6"
        >
          <h2 id="playlist-add-songs-heading" className="font-display text-lg font-semibold">
            Add songs to this playlist
          </h2>
          <p className="mt-1 text-sm text-muted">Search the catalogue for ready tracks to add.</p>

          <form
            onSubmit={(e) => void handleSearchSongs(e)}
            className="mt-4 flex max-w-xl items-end gap-3"
          >
            <div className="flex-1">
              <Input
                id="playlist-song-search"
                label="Find a song"
                placeholder="Search by song title"
                value={songQuery}
                onChange={(e) => setSongQuery(e.target.value)}
              />
            </div>
            <Button type="submit" disabled={searchingSongs}>
              {searchingSongs ? "Searching..." : "Search"}
            </Button>
          </form>

          {searchError ? (
            <p role="alert" className="mt-3 text-sm text-danger">
              {searchError}
            </p>
          ) : null}

          {searchResults.length > 0 ? (
            <ul className="mt-4 flex flex-col divide-y divide-line rounded-tile border border-line bg-canvas">
              {searchResults.map((hit) => {
                const alreadyAdded = existingSongIds.has(hit.id);
                return (
                  <li key={hit.id} className="flex items-center justify-between gap-4 px-4 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-content">{hit.title}</p>
                      <p className="truncate text-xs text-muted">
                        {hit.artist_names.join(", ") || "Unknown artist"} ·{" "}
                        {formatDuration(hit.duration_ms)}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant={alreadyAdded ? "ghost" : "secondary"}
                      disabled={alreadyAdded || addingSongId === hit.id}
                      onClick={() => void handleAddSong(hit)}
                      aria-label={`Add ${hit.title} to playlist`}
                      className="h-9 px-4 text-xs"
                    >
                      {alreadyAdded ? "Added" : addingSongId === hit.id ? "Adding..." : "Add"}
                    </Button>
                  </li>
                );
              })}
            </ul>
          ) : null}
        </section>
      ) : null}

      <Dialog open={editOpen} title="Edit playlist details" onClose={() => setEditOpen(false)}>
        <form onSubmit={(e) => void handleSaveDetails(e)} className="flex flex-col gap-4" noValidate>
          <Input
            id="edit-playlist-name"
            label="Name"
            value={editName}
            onChange={(e) => setEditName(e.target.value)}
            maxLength={100}
            required
          />
          <div className="flex flex-col gap-1.5">
            <label htmlFor="edit-playlist-description" className="text-sm font-medium text-muted">
              Description
            </label>
            <textarea
              id="edit-playlist-description"
              rows={3}
              maxLength={1000}
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
              className="rounded-control border border-line bg-raised px-4 py-2.5 text-sm text-content placeholder:text-faint hover:border-line-strong"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="edit-playlist-visibility" className="text-sm font-medium text-muted">
              Visibility
            </label>
            <select
              id="edit-playlist-visibility"
              value={editVisibility}
              onChange={(e) => setEditVisibility(e.target.value as PlaylistVisibility)}
              className="h-11 rounded-control border border-line bg-raised px-3 text-sm text-content hover:border-line-strong"
            >
              <option value="private">Private</option>
              <option value="unlisted">Unlisted</option>
              <option value="public">Public</option>
            </select>
          </div>
          {editError ? (
            <p role="alert" className="text-sm text-danger">
              {editError}
            </p>
          ) : null}
          <div className="flex justify-end gap-3 pt-2">
            <Button type="button" variant="secondary" onClick={() => setEditOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={savingEdit}>
              {savingEdit ? "Saving..." : "Save changes"}
            </Button>
          </div>
        </form>
      </Dialog>

      <Dialog open={deleteOpen} title="Delete playlist" onClose={() => setDeleteOpen(false)}>
        <p className="text-sm text-muted">
          Are you sure you want to delete <span className="font-semibold text-content">{playlist.name}</span>?
          This action cannot be undone.
        </p>
        <div className="mt-6 flex justify-end gap-3">
          <Button type="button" variant="secondary" onClick={() => setDeleteOpen(false)}>
            Cancel
          </Button>
          <Button
            type="button"
            disabled={deleting}
            onClick={() => void handleDeletePlaylist()}
          >
            {deleting ? "Deleting..." : "Confirm delete"}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
