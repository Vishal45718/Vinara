import { apiFetch } from "./client";
import type {
  CursorPage,
  NewReleaseAlbum,
  TrendingResponse,
  TrendingWindow,
} from "./types";

export async function getTrending(window: TrendingWindow = "7d"): Promise<TrendingResponse> {
  return apiFetch<TrendingResponse>(`/api/v1/trending?window=${window}`, {
    method: "GET",
    auth: false,
  });
}

export async function getNewReleases(limit = 10): Promise<CursorPage<NewReleaseAlbum>> {
  return apiFetch<CursorPage<NewReleaseAlbum>>(
    `/api/v1/discover/new-releases?limit=${limit}`,
    {
      method: "GET",
      auth: false,
    },
  );
}
