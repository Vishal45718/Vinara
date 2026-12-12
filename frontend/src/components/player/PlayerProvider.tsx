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
import type { PlaybackQualityCap, PlaybackSnapshot } from "@/lib/player/engine";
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
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem("sonara_access_token");
}

export function PlayerProvider({ children }: { children: ReactNode }) {
  const [queue, dispatch] = useReducer(queueReducer, INITIAL_QUEUE_STATE);
  const [muted, setMuted] = useState(false);
  const previousVolumeRef = useRef(1);
  const lastPlayedIdRef = useRef<string | null>(null);

  const player = usePlayer({ getAccessToken: defaultGetAccessToken });
  const { audioRef, state: playback, playSong, resume, pause, togglePlayback, seek, setVolume, setQualityCap } = player;

  const currentTrack = useMemo(() => getCurrentTrack(queue), [queue]);
  const nextTrack = useMemo(() => getNextTrack(queue), [queue]);
  const canNext = useMemo(() => hasNext(queue), [queue]);
  const canPrevious = useMemo(() => hasPrevious(queue), [queue]);

  // Trigger playback when the active queue track changes.
  useEffect(() => {
    const trackId = currentTrack?.id ?? null;
    if (trackId && trackId !== lastPlayedIdRef.current) {
      lastPlayedIdRef.current = trackId;
      playSong(trackId);
    } else if (!trackId) {
      lastPlayedIdRef.current = null;
    }
  }, [currentTrack?.id, playSong]);

  // Advance queue or repeat current track when audio ends.
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const handleEnded = () => {
      if (queue.repeat === "one") {
        seek(0);
        resume();
      } else {
        dispatch({ type: "NEXT" });
      }
    };
    audio.addEventListener("ended", handleEnded);
    return () => audio.removeEventListener("ended", handleEnded);
  }, [audioRef, queue.repeat, resume, seek]);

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
    pause();
    dispatch({ type: "CLEAR" });
  }, [pause]);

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
