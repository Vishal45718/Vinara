"use client";

import { useCallback, useEffect, useState } from "react";
import { useSession } from "@/hooks/useSession";
import { ApiRequestError } from "@/lib/api/client";
import { likeSong, listLikedSongs, unlikeSong } from "@/lib/api/catalogue";

export interface LikedNotice {
  tone: "neutral" | "accent" | "danger";
  message: string;
}

export function useLikedSongs(onNotice?: (notice: LikedNotice) => void) {
  const { status } = useSession();
  const [likedById, setLikedById] = useState<Record<string, boolean>>({});
  const [pendingIds, setPendingIds] = useState<Record<string, boolean>>({});

  const seedLikedSongs = useCallback(
    (items: Array<{ id: string; liked?: boolean }>) => {
      setLikedById((prev) => {
        let changed = false;
        const next = { ...prev };
        for (const item of items) {
          if (item.liked && next[item.id] === undefined) {
            next[item.id] = true;
            changed = true;
          }
        }
        return changed ? next : prev;
      });
    },
    [],
  );

  useEffect(() => {
    if (status !== "authenticated") {
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const page = await listLikedSongs({ limit: 100 });
        if (cancelled) return;
        setLikedById((prev) => {
          const next = { ...prev };
          for (const item of page.items) {
            if (item.liked) {
              next[item.song_id] = true;
            }
          }
          return next;
        });
      } catch {
        // Best-effort hydration: public endpoints do not yet resolve per-user liked status.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [status]);

  const isLiked = useCallback(
    (songId: string, fallback = false): boolean => {
      const stored = likedById[songId];
      return stored !== undefined ? stored : fallback;
    },
    [likedById],
  );

  const toggleLike = useCallback(
    async (songId: string, currentLikedFallback = false) => {
      if (status !== "authenticated") {
        onNotice?.({ tone: "neutral", message: "Log in to like songs." });
        return;
      }
      if (pendingIds[songId]) return;

      const previous = likedById[songId] ?? currentLikedFallback;
      const optimistic = !previous;

      setLikedById((prev) => ({ ...prev, [songId]: optimistic }));
      setPendingIds((prev) => ({ ...prev, [songId]: true }));

      try {
        if (optimistic) {
          await likeSong(songId);
        } else {
          await unlikeSong(songId);
        }
      } catch (err) {
        setLikedById((prev) => ({ ...prev, [songId]: previous }));
        const message =
          err instanceof ApiRequestError ? err.message : "Unable to update liked songs.";
        onNotice?.({ tone: "danger", message });
      } finally {
        setPendingIds((prev) => {
          const next = { ...prev };
          delete next[songId];
          return next;
        });
      }
    },
    [likedById, onNotice, pendingIds, status],
  );

  return { isLiked, seedLikedSongs, toggleLike, pendingIds };
}
