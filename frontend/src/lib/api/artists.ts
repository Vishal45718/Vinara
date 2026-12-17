import { apiFetch } from "./client";
import type {
  ArtistPublicRead,
  ArtistTopSongsResponse,
  CursorPage,
  FollowedArtistsPage,
  SongPublicRead,
} from "./types";

export interface ArtistRequestOptions {
  fetchImpl?: typeof fetch;
}

export interface CursorPageParams {
  limit?: number;
  cursor?: string | null;
  fetchImpl?: typeof fetch;
}

export async function getArtist(
  artistId: string,
  options: ArtistRequestOptions = {},
): Promise<ArtistPublicRead> {
  return apiFetch<ArtistPublicRead>(`/api/v1/artists/${encodeURIComponent(artistId)}`, {
    method: "GET",
    auth: false,
    fetchImpl: options.fetchImpl,
  });
}

export async function getArtistTopSongs(
  artistId: string,
  limit = 10,
  options: ArtistRequestOptions = {},
): Promise<ArtistTopSongsResponse> {
  return apiFetch<ArtistTopSongsResponse>(
    `/api/v1/artists/${encodeURIComponent(artistId)}/top-songs?limit=${limit}`,
    {
      method: "GET",
      auth: false,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function getArtistSongs(
  artistId: string,
  { limit = 20, cursor = null, fetchImpl }: CursorPageParams = {},
): Promise<CursorPage<SongPublicRead>> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) {
    params.set("cursor", cursor);
  }
  return apiFetch<CursorPage<SongPublicRead>>(
    `/api/v1/artists/${encodeURIComponent(artistId)}/songs?${params.toString()}`,
    {
      method: "GET",
      auth: false,
      fetchImpl,
    },
  );
}

export async function followArtist(
  artistId: string,
  options: ArtistRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(`/api/v1/artists/${encodeURIComponent(artistId)}/follow`, {
    method: "POST",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function unfollowArtist(
  artistId: string,
  options: ArtistRequestOptions = {},
): Promise<void> {
  await apiFetch<void>(`/api/v1/artists/${encodeURIComponent(artistId)}/follow`, {
    method: "DELETE",
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function listFollowedArtists({
  limit = 100,
  cursor = null,
  fetchImpl,
}: CursorPageParams = {}): Promise<FollowedArtistsPage> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) {
    params.set("cursor", cursor);
  }
  return apiFetch<FollowedArtistsPage>(`/api/v1/users/me/following?${params.toString()}`, {
    method: "GET",
    auth: true,
    fetchImpl,
  });
}
