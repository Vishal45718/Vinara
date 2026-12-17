"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/Button";
import { Cover } from "@/components/ui/Cover";
import { Dialog } from "@/components/ui/Dialog";
import { EmptyState } from "@/components/ui/EmptyState";
import { Input } from "@/components/ui/Input";
import { PageHeader } from "@/components/ui/PageHeader";
import { Skeleton } from "@/components/ui/Skeleton";
import { Toast, type ToastTone } from "@/components/ui/Toast";
import { useSession } from "@/hooks/useSession";
import { ApiRequestError } from "@/lib/api/client";
import { createPlaylist, listMyPlaylists } from "@/lib/api/playlists";
import type { PlaylistRead, PlaylistVisibility } from "@/lib/api/types";

const VISIBILITY_LABELS: Record<PlaylistVisibility, string> = {
  private: "Private",
  unlisted: "Unlisted",
  public: "Public",
};

export function PlaylistsIndexView() {
  const { status } = useSession();

  const [playlists, setPlaylists] = useState<PlaylistRead[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [descriptionInput, setDescriptionInput] = useState("");
  const [visibilityInput, setVisibilityInput] = useState<PlaylistVisibility>("private");
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [toast, setToast] = useState<{ tone: ToastTone; message: string } | null>(null);

  const loadPlaylists = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const page = await listMyPlaylists({ limit: 20 });
      setPlaylists(page.items);
      setNextCursor(page.next_cursor);
    } catch (err) {
      setError(err instanceof ApiRequestError ? err.message : "Unable to load playlists.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (status === "authenticated") {
      void loadPlaylists();
    } else if (status === "unauthenticated") {
      setPlaylists([]);
      setNextCursor(null);
      setError(null);
      setLoading(false);
    }
  }, [loadPlaylists, status]);

  async function handleLoadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await listMyPlaylists({ limit: 20, cursor: nextCursor });
      setPlaylists((prev) => [...prev, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch (err) {
      setToast({
        tone: "danger",
        message: err instanceof ApiRequestError ? err.message : "Unable to load more playlists.",
      });
    } finally {
      setLoadingMore(false);
    }
  }

  function openCreateDialog() {
    setNameInput("");
    setDescriptionInput("");
    setVisibilityInput("private");
    setFormError(null);
    setCreateOpen(true);
  }

  async function handleCreateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmedName = nameInput.trim();
    if (!trimmedName) {
      setFormError("Playlist name is required.");
      return;
    }
    if (trimmedName.length > 100) {
      setFormError("Playlist name must be 100 characters or fewer.");
      return;
    }
    if (descriptionInput.length > 1000) {
      setFormError("Description must be 1000 characters or fewer.");
      return;
    }

    setSubmitting(true);
    setFormError(null);
    try {
      const created = await createPlaylist({
        name: trimmedName,
        description: descriptionInput.trim() ? descriptionInput.trim() : null,
        visibility: visibilityInput,
      });
      setPlaylists((prev) => [created, ...prev]);
      setCreateOpen(false);
      setToast({ tone: "accent", message: "Playlist created." });
    } catch (err) {
      setFormError(err instanceof ApiRequestError ? err.message : "Unable to create playlist.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <PageHeader title="Your playlists">
          Organize tracks into private, unlisted, or public collections.
        </PageHeader>
        {status === "authenticated" ? (
          <Button type="button" onClick={openCreateDialog}>
            Create playlist
          </Button>
        ) : null}
      </div>

      {toast ? (
        <Toast message={toast.message} tone={toast.tone} onDismiss={() => setToast(null)} />
      ) : null}

      {status === "loading" || loading ? (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
          {Array.from({ length: 4 }, (_, i) => (
            <div key={i} className="rounded-tile bg-surface p-3">
              <Cover />
              <Skeleton className="mt-3 h-3 w-3/4" />
              <Skeleton className="mt-2 h-3 w-1/2" />
            </div>
          ))}
        </div>
      ) : status === "unauthenticated" ? (
        <div>
          <EmptyState title="Sign in to view your playlists">
            Log in or create an account to build and manage playlists.
          </EmptyState>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              href="/login"
              className="inline-flex h-10 items-center justify-center rounded-control bg-accent px-5 text-sm font-semibold text-on-accent transition-colors hover:bg-accent-strong"
            >
              Log in
            </Link>
            <Link
              href="/register"
              className="inline-flex h-10 items-center justify-center rounded-control border border-line bg-raised px-5 text-sm font-semibold text-content transition-colors hover:bg-hover"
            >
              Create account
            </Link>
          </div>
        </div>
      ) : error ? (
        <div
          role="alert"
          className="flex flex-col items-start gap-3 rounded-tile border border-danger bg-surface p-6 text-sm"
        >
          <p className="text-danger">{error}</p>
          <Button onClick={() => void loadPlaylists()}>Try again</Button>
        </div>
      ) : playlists.length === 0 ? (
        <div>
          <EmptyState title="You have no playlists">
            Create a playlist to collect songs you want to keep together.
          </EmptyState>
          <div className="mt-6 flex justify-center">
            <Button type="button" onClick={openCreateDialog}>
              Create playlist
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
            {playlists.map((playlist) => (
              <Link
                key={playlist.id}
                href={`/playlists/${playlist.id}`}
                className="rounded-tile bg-surface p-3 transition-colors hover:bg-raised"
              >
                <Cover />
                <p className="mt-3 truncate text-sm font-semibold text-content">{playlist.name}</p>
                <p className="mt-0.5 truncate text-xs text-muted">
                  {VISIBILITY_LABELS[playlist.visibility]}
                  {playlist.description ? ` · ${playlist.description}` : ""}
                </p>
              </Link>
            ))}
          </div>
          {nextCursor ? (
            <div>
              <Button
                type="button"
                variant="secondary"
                disabled={loadingMore}
                onClick={() => void handleLoadMore()}
              >
                {loadingMore ? "Loading..." : "Load more"}
              </Button>
            </div>
          ) : null}
        </div>
      )}

      <Dialog open={createOpen} title="Create playlist" onClose={() => setCreateOpen(false)}>
        <form onSubmit={(e) => void handleCreateSubmit(e)} className="flex flex-col gap-4" noValidate>
          <Input
            id="create-playlist-name"
            label="Name"
            placeholder="Road trip"
            value={nameInput}
            onChange={(e) => setNameInput(e.target.value)}
            maxLength={100}
            required
          />
          <div className="flex flex-col gap-1.5">
            <label htmlFor="create-playlist-description" className="text-sm font-medium text-muted">
              Description
            </label>
            <textarea
              id="create-playlist-description"
              rows={3}
              maxLength={1000}
              placeholder="Optional description"
              value={descriptionInput}
              onChange={(e) => setDescriptionInput(e.target.value)}
              className="rounded-control border border-line bg-raised px-4 py-2.5 text-sm text-content placeholder:text-faint hover:border-line-strong"
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="create-playlist-visibility" className="text-sm font-medium text-muted">
              Visibility
            </label>
            <select
              id="create-playlist-visibility"
              value={visibilityInput}
              onChange={(e) => setVisibilityInput(e.target.value as PlaylistVisibility)}
              className="h-11 rounded-control border border-line bg-raised px-3 text-sm text-content hover:border-line-strong"
            >
              <option value="private">Private</option>
              <option value="unlisted">Unlisted</option>
              <option value="public">Public</option>
            </select>
          </div>
          {formError ? (
            <p role="alert" className="text-sm text-danger">
              {formError}
            </p>
          ) : null}
          <div className="flex justify-end gap-3 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Creating..." : "Create"}
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  );
}
