import { apiFetch } from "./client";
import type { SearchResponse, SearchType } from "./types";

export interface SearchParams {
  q: string;
  type?: SearchType;
  limit?: number;
  offset?: number;
  fetchImpl?: typeof fetch;
}

export async function searchCatalog({
  q,
  type = "all",
  limit = 20,
  offset = 0,
  fetchImpl,
}: SearchParams): Promise<SearchResponse> {
  const params = new URLSearchParams({
    q,
    type,
    limit: String(limit),
    offset: String(offset),
  });
  return apiFetch<SearchResponse>(`/api/v1/search?${params.toString()}`, {
    method: "GET",
    auth: false,
    fetchImpl,
  });
}
