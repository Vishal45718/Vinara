import { apiFetch } from "./client";
import type {
  CursorPage,
  PlaylistCreateRequest,
  PlaylistDetailRead,
  PlaylistRead,
  PlaylistReplaceRequest,
  PlaylistSongAddRequest,
  PlaylistSongEntry,
  PlaylistSongMoveRequest,
} from "./types";

export interface PlaylistRequestOptions {
  fetchImpl?: typeof fetch;
}

export async function listMyPlaylists({
  limit = 20,
  cursor = null,
  fetchImpl,
}: {
  limit?: number;
  cursor?: string | null;
  fetchImpl?: typeof fetch;
} = {}): Promise<CursorPage<PlaylistRead>> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) {
    params.set("cursor", cursor);
  }
  return apiFetch<CursorPage<PlaylistRead>>(`/api/v1/playlists?${params.toString()}`, {
    method: "GET",
    auth: true,
    fetchImpl,
  });
}

export async function createPlaylist(
  payload: PlaylistCreateRequest,
  options: PlaylistRequestOptions = {},
): Promise<PlaylistRead> {
  return apiFetch<PlaylistRead>("/api/v1/playlists", {
    method: "POST",
    body: payload,
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function getPlaylist(
  playlistId: string,
  options: PlaylistRequestOptions = {},
): Promise<PlaylistDetailRead> {
  return apiFetch<PlaylistDetailRead>(`/api/v1/playlists/${encodeURIComponent(playlistId)}`, {
    method: "GET",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function replacePlaylist(
  playlistId: string,
  payload: PlaylistReplaceRequest,
  options: PlaylistRequestOptions = {},
): Promise<PlaylistRead> {
  return apiFetch<PlaylistRead>(`/api/v1/playlists/${encodeURIComponent(playlistId)}`, {
    method: "PUT",
    body: payload,
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function deletePlaylist(
  playlistId: string,
  options: PlaylistRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(`/api/v1/playlists/${encodeURIComponent(playlistId)}`, {
    method: "DELETE",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function addSongToPlaylist(
  playlistId: string,
  payload: PlaylistSongAddRequest,
  options: PlaylistRequestOptions = {},
): Promise<PlaylistSongEntry> {
  return apiFetch<PlaylistSongEntry>(
    `/api/v1/playlists/${encodeURIComponent(playlistId)}/songs`,
    {
      method: "POST",
      body: payload,
      auth: true,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function removeSongFromPlaylist(
  playlistId: string,
  songId: string,
  options: PlaylistRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(
    `/api/v1/playlists/${encodeURIComponent(playlistId)}/songs/${encodeURIComponent(songId)}`,
    {
      method: "DELETE",
      auth: true,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function moveSongInPlaylist(
  playlistId: string,
  songId: string,
  payload: PlaylistSongMoveRequest,
  options: PlaylistRequestOptions = {},
): Promise<PlaylistSongEntry> {
  return apiFetch<PlaylistSongEntry>(
    `/api/v1/playlists/${encodeURIComponent(playlistId)}/songs/${encodeURIComponent(songId)}`,
    {
      method: "PATCH",
      body: payload,
      auth: true,
      fetchImpl: options.fetchImpl,
    },
  );
}
