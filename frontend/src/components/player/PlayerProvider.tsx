"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { usePlayer } from "@/hooks/usePlayer";
import { API_BASE_URL } from "@/lib/api/client";
import { getAccessToken } from "@/lib/api/tokens";
import type { PlaybackQualityCap, PlaybackSnapshot } from "@/lib/player/engine";
import { PlaybackEventBuffer, type ClientPlaybackEvent } from "@/lib/player/events";
import {
  INITIAL_QUEUE_STATE,
  getCurrentTrack,
  getNextTrack,
  hasNext,
  hasPrevious,
  queueReducer,
  type QueueState,
  type QueueTrack,
} from "@/lib/player/queue";
import { PlaybackSessionTracker } from "@/lib/player/tracking";

export type PlayerContextValue = {
  audioRef: RefObject<HTMLAudioElement | null>;
  playback: PlaybackSnapshot;
  queue: QueueState;
  currentTrack: QueueTrack | null;
  nextTrack: QueueTrack | null;
  canNext: boolean;
  canPrevious: boolean;
  muted: boolean;
  setQueue: (items: QueueTrack[], startIndex?: number) => void;
  enqueue: (track: QueueTrack) => void;
  playNext: (track: QueueTrack) => void;
  removeAt: (index: number) => void;
  reorderQueue: (fromIndex: number, toIndex: number) => void;
  clearQueue: () => void;
  next: () => void;
  previous: () => void;
  jumpTo: (index: number) => void;
  toggleShuffle: () => void;
  cycleRepeat: () => void;
  playSong: (songId: string, qualityCap?: PlaybackQualityCap) => void;
  retryPlayback: () => void;
  clearError: () => void;
  resume: () => void;
  pause: () => void;
  togglePlayback: () => void;
  seek: (seconds: number) => void;
  setVolume: (volume: number) => void;
  toggleMute: () => void;
  setQualityCap: (qualityCap: PlaybackQualityCap) => void;
};

const PlayerContext = createContext<PlayerContextValue | null>(null);

async function defaultGetAccessToken(): Promise<string | null> {
  const token = getAccessToken();
  if (token) return token;
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem("sonara_access_token");
  } catch {
    return null;
  }
}

export function PlayerProvider({ children }: { children: ReactNode }) {
  const [queue, dispatch] = useReducer(queueReducer, INITIAL_QUEUE_STATE);
  const [muted, setMuted] = useState(false);
  const previousVolumeRef = useRef(1);
  const lastPlayedIdRef = useRef<string | null>(null);

  const eventBufferRef = useRef<PlaybackEventBuffer | null>(null);
  const trackerRef = useRef<PlaybackSessionTracker | null>(null);

  if (!trackerRef.current) {
    trackerRef.current = new PlaybackSessionTracker();
  }
  if (!eventBufferRef.current) {
    eventBufferRef.current = new PlaybackEventBuffer({
      apiBaseUrl: `${API_BASE_URL.replace(/\/$/, "")}/api/v1`,
      getAccessToken: defaultGetAccessToken,
    });
  }

  const emitEvent = useCallback((event: ClientPlaybackEvent | null) => {
    if (!event || !eventBufferRef.current) return;
    eventBufferRef.current.enqueue(event);
    void eventBufferRef.current.flush();
  }, []);

  const player = usePlayer({ getAccessToken: defaultGetAccessToken });
  const {
    audioRef,
    state: playback,
    playSong,
    resume,
    pause,
    togglePlayback,
    seek,
    setVolume,
    setQualityCap,
    stop,
    clearError,
  } = player;

  const currentTrack = useMemo(() => getCurrentTrack(queue), [queue]);
  const nextTrack = useMemo(() => getNextTrack(queue), [queue]);
  const canNext = useMemo(() => hasNext(queue), [queue]);
  const canPrevious = useMemo(() => hasPrevious(queue), [queue]);

  // Flush buffered playback events when connectivity returns or tab hides.
  useEffect(() => {
    const buffer = eventBufferRef.current;
    if (!buffer) return;
    void buffer.flush();

    const handleOnline = () => {
      void buffer.flush();
    };
    const handleVisibility = () => {
      if (document.visibilityState === "hidden") {
        void buffer.flush();
      }
    };
    window.addEventListener("online", handleOnline);
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      window.removeEventListener("online", handleOnline);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, []);

  // Trigger playback and track skip transitions when active queue track changes.
  useEffect(() => {
    const tracker = trackerRef.current;
    const trackId = currentTrack?.id ?? null;

    if (trackId && trackId !== lastPlayedIdRef.current) {
      lastPlayedIdRef.current = trackId;
      if (tracker) {
        emitEvent(tracker.beginTrack(trackId));
      }
      playSong(trackId);
    } else if (!trackId) {
      lastPlayedIdRef.current = null;
      if (tracker && tracker.getActiveSongId() !== null) {
        emitEvent(tracker.finish("stop"));
      }
    }
  }, [currentTrack?.id, emitEvent, playSong]);

  // Sync playback status, bitrate, version, position, and start events.
  useEffect(() => {
    const tracker = trackerRef.current;
    if (!tracker || !playback.songId) return;

    const effectiveBitrate = playback.currentBitrateKbps ?? playback.maxBitrateKbps;
    tracker.updateStreamMetadata(playback.songId, playback.version, effectiveBitrate);
    tracker.updatePositionSeconds(playback.currentTime);

    if (playback.status === "playing") {
      emitEvent(tracker.markPlaying());
    } else if (playback.status === "paused" || playback.status === "error") {
      tracker.markPaused();
    }
  }, [
    emitEvent,
    playback.currentBitrateKbps,
    playback.currentTime,
    playback.maxBitrateKbps,
    playback.songId,
    playback.status,
    playback.version,
  ]);

  // Advance queue or repeat current track when audio ends, emitting complete event.
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const handleEnded = () => {
      const tracker = trackerRef.current;
      if (tracker) {
        emitEvent(tracker.finish("complete"));
      }
      if (queue.repeat === "one" && currentTrack) {
        if (tracker) {
          emitEvent(tracker.beginTrack(currentTrack.id));
        }
        seek(0);
        resume();
      } else {
        dispatch({ type: "NEXT" });
      }
    };
    audio.addEventListener("ended", handleEnded);
    return () => audio.removeEventListener("ended", handleEnded);
  }, [audioRef, currentTrack, emitEvent, queue.repeat, resume, seek]);

  const setQueue = useCallback((items: QueueTrack[], startIndex = 0) => {
    dispatch({ type: "SET_QUEUE", items, startIndex });
  }, []);

  const enqueue = useCallback((track: QueueTrack) => {
    dispatch({ type: "ENQUEUE", track });
  }, []);

  const playNext = useCallback((track: QueueTrack) => {
    dispatch({ type: "PLAY_NEXT", track });
  }, []);

  const removeAt = useCallback((index: number) => {
    dispatch({ type: "REMOVE_AT", index });
  }, []);

  const reorderQueue = useCallback((fromIndex: number, toIndex: number) => {
    dispatch({ type: "REORDER", fromIndex, toIndex });
  }, []);

  const clearQueue = useCallback(() => {
    const tracker = trackerRef.current;
    if (tracker) {
      emitEvent(tracker.finish("stop"));
    }
    stop();
    dispatch({ type: "CLEAR" });
  }, [emitEvent, stop]);

  const next = useCallback(() => {
    dispatch({ type: "NEXT" });
  }, []);

  const previous = useCallback(() => {
    dispatch({ type: "PREVIOUS" });
  }, []);

  const jumpTo = useCallback((index: number) => {
    dispatch({ type: "JUMP_TO", index });
  }, []);

  const toggleShuffle = useCallback(() => {
    dispatch({ type: "TOGGLE_SHUFFLE" });
  }, []);

  const cycleRepeat = useCallback(() => {
    dispatch({ type: "CYCLE_REPEAT" });
  }, []);

  const retryPlayback = useCallback(() => {
    if (!currentTrack) return;
    playSong(currentTrack.id);
  }, [currentTrack, playSong]);

  const toggleMute = useCallback(() => {
    if (muted) {
      setMuted(false);
      setVolume(previousVolumeRef.current > 0 ? previousVolumeRef.current : 1);
    } else {
      if (playback.volume > 0) previousVolumeRef.current = playback.volume;
      setMuted(true);
      setVolume(0);
    }
  }, [muted, playback.volume, setVolume]);

  // Wire Media Session API metadata and hardware/OS media key handlers.
  useEffect(() => {
    if (typeof navigator === "undefined" || !("mediaSession" in navigator)) return;
    const mediaSession = navigator.mediaSession;

    if (currentTrack && typeof MediaMetadata !== "undefined") {
      mediaSession.metadata = new MediaMetadata({
        title: currentTrack.title,
        artist: currentTrack.artistName ?? "Unknown artist",
      });
    } else {
      mediaSession.metadata = null;
    }

    if (playback.status === "playing") {
      mediaSession.playbackState = "playing";
    } else if (playback.status === "paused" || playback.status === "loading") {
      mediaSession.playbackState = "paused";
    } else {
      mediaSession.playbackState = "none";
    }
  }, [currentTrack, playback.status]);

  useEffect(() => {
    if (typeof navigator === "undefined" || !("mediaSession" in navigator)) return;
    const mediaSession = navigator.mediaSession;
    const duration =
      playback.duration > 0 ? playback.duration : (currentTrack?.durationMs ?? 0) / 1000;
    if (
      typeof mediaSession.setPositionState === "function" &&
      duration > 0 &&
      Number.isFinite(playback.currentTime) &&
      playback.currentTime >= 0 &&
      playback.currentTime <= duration
    ) {
      try {
        mediaSession.setPositionState({
          duration,
          position: playback.currentTime,
          playbackRate: 1,
        });
      } catch {
        // Some browsers reject transient position states before metadata settles.
      }
    }
  }, [currentTrack?.durationMs, playback.currentTime, playback.duration]);

  useEffect(() => {
    if (typeof navigator === "undefined" || !("mediaSession" in navigator)) return;
    const mediaSession = navigator.mediaSession;

    const safeSetHandler = (
      action: MediaSessionAction,
      handler: MediaSessionActionHandler | null,
    ) => {
      try {
        mediaSession.setActionHandler(action, handler);
      } catch {
        // Ignore unsupported media session actions in older browsers.
      }
    };

    safeSetHandler("play", () => resume());
    safeSetHandler("pause", () => pause());
    safeSetHandler("previoustrack", canPrevious ? () => previous() : null);
    safeSetHandler("nexttrack", canNext ? () => next() : null);
    safeSetHandler("seekto", (details) => {
      if (typeof details.seekTime === "number") {
        seek(details.seekTime);
      }
    });

    return () => {
      safeSetHandler("play", null);
      safeSetHandler("pause", null);
      safeSetHandler("previoustrack", null);
      safeSetHandler("nexttrack", null);
      safeSetHandler("seekto", null);
    };
  }, [canNext, canPrevious, next, pause, previous, resume, seek]);

  const value = useMemo<PlayerContextValue>(
    () => ({
      audioRef,
      playback,
      queue,
      currentTrack,
      nextTrack,
      canNext,
      canPrevious,
      muted,
      setQueue,
      enqueue,
      playNext,
      removeAt,
      reorderQueue,
      clearQueue,
      next,
      previous,
      jumpTo,
      toggleShuffle,
      cycleRepeat,
      playSong,
      retryPlayback,
      clearError,
      resume,
      pause,
      togglePlayback,
      seek,
      setVolume,
      toggleMute,
      setQualityCap,
    }),
    [
      audioRef,
      playback,
      queue,
      currentTrack,
      nextTrack,
      canNext,
      canPrevious,
      muted,
      setQueue,
      enqueue,
      playNext,
      removeAt,
      reorderQueue,
      clearQueue,
      next,
      previous,
      jumpTo,
      toggleShuffle,
      cycleRepeat,
      playSong,
      retryPlayback,
      clearError,
      resume,
      pause,
      togglePlayback,
      seek,
      setVolume,
      toggleMute,
      setQualityCap,
    ],
  );

  return <PlayerContext.Provider value={value}>{children}</PlayerContext.Provider>;
}

export function usePlayerContext(): PlayerContextValue {
  const ctx = useContext(PlayerContext);
  if (!ctx) throw new Error("usePlayerContext must be used inside PlayerProvider");
  return ctx;
}
