import { apiFetch } from "./client";
import type {
  AlbumPublicRead,
  LikedSongsPage,
  RelatedAlbumsResponse,
  SongPublicRead,
} from "./types";

export interface CatalogueRequestOptions {
  fetchImpl?: typeof fetch;
}

export async function getSong(
  songId: string,
  options: CatalogueRequestOptions = {},
): Promise<SongPublicRead> {
  return apiFetch<SongPublicRead>(`/api/v1/songs/${encodeURIComponent(songId)}`, {
    method: "GET",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function getAlbum(
  albumId: string,
  options: CatalogueRequestOptions = {},
): Promise<AlbumPublicRead> {
  return apiFetch<AlbumPublicRead>(`/api/v1/albums/${encodeURIComponent(albumId)}`, {
    method: "GET",
    auth: false,
    fetchImpl: options.fetchImpl,
  });
}

export async function getRelatedAlbums(
  albumId: string,
  limit = 10,
  options: CatalogueRequestOptions = {},
): Promise<RelatedAlbumsResponse> {
  return apiFetch<RelatedAlbumsResponse>(
    `/api/v1/albums/${encodeURIComponent(albumId)}/related?limit=${limit}`,
    {
      method: "GET",
      auth: false,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function likeSong(
  songId: string,
  options: CatalogueRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(`/api/v1/songs/${encodeURIComponent(songId)}/like`, {
    method: "POST",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function unlikeSong(
  songId: string,
  options: CatalogueRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(`/api/v1/songs/${encodeURIComponent(songId)}/like`, {
    method: "DELETE",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function listLikedSongs({
  limit = 100,
  cursor = null,
  fetchImpl,
}: {
  limit?: number;
  cursor?: string | null;
  fetchImpl?: typeof fetch;
} = {}): Promise<LikedSongsPage> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) {
    params.set("cursor", cursor);
  }
  return apiFetch<LikedSongsPage>(`/api/v1/users/me/liked-songs?${params.toString()}`, {
    method: "GET",
    auth: true,
    fetchImpl,
  });
}
