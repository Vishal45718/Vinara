"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useSession } from "@/hooks/useSession";
import {
  completeSongUpload,
  initSongUpload,
  listMySongs,
  retryFailedSongUpload,
} from "@/lib/api/uploads";
import type { ArtistDashboardSong } from "@/lib/api/types";
import { ApiRequestError } from "@/lib/api/client";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/Input";
import { PageHeader } from "@/components/ui/PageHeader";

const ACCEPTED_TYPES = new Set([
  "audio/mpeg",
  "audio/mp3",
  "audio/mp4",
  "audio/aac",
  "audio/x-m4a",
  "audio/m4a",
  "audio/flac",
  "audio/x-flac",
  "audio/wav",
  "audio/x-wav",
  "audio/wave",
  "audio/vnd.wave",
  "audio/ogg",
  "application/ogg",
  "audio/opus",
]);
const MAX_FILE_SIZE = 209_715_200;

function statusClasses(status: ArtistDashboardSong["status"]): string {
  if (status === "READY") return "border-success text-success";
  if (status === "FAILED") return "border-danger text-danger";
  return "border-line-strong text-muted";
}

function uploadFile(
  url: string,
  headers: Record<string, string>,
  file: File,
  onProgress: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    Object.entries(headers).forEach(([name, value]) => xhr.setRequestHeader(name, value));
    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    });
    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new Error(`Upload failed with status ${xhr.status}.`));
    });
    xhr.addEventListener("error", () => reject(new Error("Upload could not reach storage.")));
    xhr.addEventListener("abort", () => reject(new Error("Upload was cancelled.")));
    xhr.send(file);
  });
}

async function sha256File(file: File): Promise<string | undefined> {
  try {
    const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return Array.from(new Uint8Array(bytes))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
  } catch {
    return undefined;
  }
}

export function ArtistStudio() {
  const { user, status: sessionStatus } = useSession();
  const [songs, setSongs] = useState<ArtistDashboardSong[]>([]);
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingList, setLoadingList] = useState(true);

  const loadSongs = useCallback(async () => {
    try {
      const page = await listMySongs({ limit: 100 });
      setSongs(page.items);
      setError(null);
    } catch (loadError) {
      setError(
        loadError instanceof ApiRequestError
          ? loadError.message
          : "The upload list could not be loaded.",
      );
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    if (sessionStatus === "authenticated" && (user?.role === "artist" || user?.role === "admin")) {
      void loadSongs();
    }
  }, [loadSongs, sessionStatus, user?.role]);

  useEffect(() => {
    const shouldPoll = songs.some(
      (song) => song.status === "UPLOADING" || song.status === "PROCESSING",
    );
    if (!shouldPoll) return;
    const timer = window.setInterval(() => void loadSongs(), 3000);
    return () => window.clearInterval(timer);
  }, [loadSongs, songs]);

  if (sessionStatus === "loading") {
    return <div className="text-muted" role="status">Loading artist studio...</div>;
  }
  if (!user || (user.role !== "artist" && user.role !== "admin")) {
    return (
      <section>
        <PageHeader title="Artist studio" />
        <div className="mt-6 rounded-tile border border-line bg-surface p-6">
          <h1 className="text-xl font-semibold text-content">Artist access required</h1>
          <p className="mt-2 text-sm text-muted">
            Sign in with an artist account to upload and manage songs.
          </p>
        </div>
      </section>
    );
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);

    if (!title.trim()) {
      setError("Enter a song title.");
      return;
    }
    if (!file) {
      setError("Choose an audio file.");
      return;
    }
    if (!ACCEPTED_TYPES.has(file.type)) {
      setError("Choose an MP3, AAC/M4A, FLAC, WAV, or Ogg/Opus file.");
      return;
    }
    if (file.size > MAX_FILE_SIZE) {
      setError("The audio file is larger than 200 MiB.");
      return;
    }

    setBusy(true);
    setUploadProgress(0);
    try {
      const init = await initSongUpload({
        title: title.trim(),
        explicit: false,
        file_name: file.name,
        content_type: file.type,
        size_bytes: file.size,
      });
      await uploadFile(
        init.upload.url,
        init.upload.headers,
        file,
        setUploadProgress,
      );
      const sha256 = await sha256File(file);
      await completeSongUpload(
        init.song_id,
        sha256 ? { asset_id: init.asset_id, sha256 } : { asset_id: init.asset_id },
      );
      setUploadProgress(null);
      setTitle("");
      setFile(null);
      await loadSongs();
    } catch (uploadError) {
      setError(
        uploadError instanceof ApiRequestError
          ? uploadError.message
          : uploadError instanceof Error
            ? uploadError.message
            : "The upload could not be completed.",
      );
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry(songId: string) {
    setBusy(true);
    setError(null);
    try {
      await retryFailedSongUpload(songId);
      await loadSongs();
    } catch (retryError) {
      setError(
        retryError instanceof ApiRequestError
          ? retryError.message
          : "The upload could not be retried.",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <PageHeader title="Artist studio" />
      <form
        onSubmit={handleSubmit}
        className="mt-6 grid gap-4 rounded-tile border border-line bg-surface p-5 md:grid-cols-[1fr_1fr_auto]"
      >
        <Input
          id="studio-title"
          label="Song title"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          placeholder="Aurora"
          disabled={busy}
          required
        />
        <div className="flex flex-col gap-1.5">
          <label htmlFor="studio-file" className="text-sm font-medium text-muted">
            Audio file
          </label>
          <input
            id="studio-file"
            type="file"
            accept=".mp3,.m4a,.aac,.flac,.wav,.ogg,.opus,audio/*"
            disabled={busy}
            onChange={(event) => {
              const selected = event.target.files?.[0] ?? null;
              setFile(selected);
              if (selected && !ACCEPTED_TYPES.has(selected.type)) {
                setError("Choose an MP3, AAC/M4A, FLAC, WAV, or Ogg/Opus file.");
              } else if (selected && selected.size > MAX_FILE_SIZE) {
                setError("The audio file is larger than 200 MiB.");
              } else {
                setError(null);
              }
            }}
            className="h-11 rounded-control border border-line bg-raised px-3 py-2 text-sm text-content file:mr-3 file:border-0 file:bg-transparent file:text-muted"
          />
        </div>
        <div className="flex items-end">
          <Button type="submit" disabled={busy}>
            {busy && uploadProgress !== null ? `Uploading ${uploadProgress}%` : "Start upload"}
          </Button>
        </div>
        {uploadProgress !== null ? (
          <div className="md:col-span-3" role="progressbar" aria-label="Upload progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={uploadProgress}>
            <div className="h-2 overflow-hidden rounded-full bg-raised">
              <div className="h-full bg-accent" style={{ width: `${uploadProgress}%` }} />
            </div>
          </div>
        ) : null}
        {error ? (
          <div className="md:col-span-3 rounded-control border border-danger px-3 py-2 text-sm text-danger" role="alert">
            {error}
          </div>
        ) : null}
      </form>

      <section aria-labelledby="studio-songs-heading" className="mt-8">
        <h2 id="studio-songs-heading" className="text-xl font-semibold text-content">Your songs</h2>
        {loadingList ? (
          <div className="mt-4 text-sm text-muted" role="status">Loading songs...</div>
        ) : songs.length === 0 ? (
          <div className="mt-4 rounded-tile border border-line bg-surface p-6 text-sm text-muted">
            No uploads yet. Choose an audio file above to publish your first song.
          </div>
        ) : (
          <ul className="mt-4 space-y-3">
            {songs.map((song) => (
              <li key={song.id} className="flex flex-col gap-3 rounded-tile border border-line bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0">
                  <p className="truncate font-semibold text-content">{song.title}</p>
                  {song.status_reason ? (
                    <p className="mt-1 text-sm text-danger">{song.status_reason}</p>
                  ) : (
                    <p className="mt-1 text-sm text-muted">
                      {song.status === "READY"
                        ? "Ready to play"
                        : song.status === "PROCESSING"
                          ? "Processing"
                          : song.status === "UPLOADING"
                            ? "Uploading"
                            : "Upload failed"}
                    </p>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  <span className={`rounded-full border px-3 py-1 text-xs font-semibold ${statusClasses(song.status)}`}>
                    {song.status}
                  </span>
                  {song.status === "FAILED" ? (
                    <Button variant="secondary" disabled={busy} onClick={() => void handleRetry(song.id)}>
                      Retry
                    </Button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
