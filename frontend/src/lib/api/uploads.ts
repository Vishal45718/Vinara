import { apiFetch } from "./client";
import type {
  ArtistDashboardSong,
  CursorPage,
  SongStatus,
  UploadCompleteRequest,
  UploadCompleteResponse,
  UploadInitRequest,
  UploadInitResponse,
  UploadRetryResponse,
} from "./types";

export interface UploadRequestOptions {
  fetchImpl?: typeof fetch;
}

export async function initSongUpload(
  payload: UploadInitRequest,
  options: UploadRequestOptions = {},
): Promise<UploadInitResponse> {
  return apiFetch<UploadInitResponse>("/api/v1/songs/upload-init", {
    method: "POST",
    body: payload,
    auth: true,
    fetchImpl: options.fetchImpl,
  });
}

export async function completeSongUpload(
  songId: string,
  payload: UploadCompleteRequest,
  options: UploadRequestOptions = {},
): Promise<UploadCompleteResponse> {
  return apiFetch<UploadCompleteResponse>(
    `/api/v1/songs/${encodeURIComponent(songId)}/upload-complete`,
    {
      method: "POST",
      body: payload,
      auth: true,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function retryFailedSongUpload(
  songId: string,
  options: UploadRequestOptions = {},
): Promise<UploadRetryResponse> {
  return apiFetch<UploadRetryResponse>(
    `/api/v1/songs/${encodeURIComponent(songId)}/retry`,
    {
      method: "POST",
      auth: true,
      fetchImpl: options.fetchImpl,
    },
  );
}

export async function listMySongs({
  limit = 20,
  cursor = null,
  status = null,
  albumId = null,
  fetchImpl,
}: {
  limit?: number;
  cursor?: string | null;
  status?: SongStatus | null;
  albumId?: string | null;
  fetchImpl?: typeof fetch;
} = {}): Promise<CursorPage<ArtistDashboardSong>> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  if (status) params.set("status", status);
  if (albumId) params.set("album_id", albumId);
  return apiFetch<CursorPage<ArtistDashboardSong>>(
    `/api/v1/artists/me/songs?${params.toString()}`,
    {
      method: "GET",
      auth: true,
      fetchImpl,
    },
  );
}
