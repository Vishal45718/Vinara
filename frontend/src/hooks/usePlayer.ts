"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  PlaybackEngine,
  type PlaybackQualityCap,
  type PlaybackSnapshot,
} from "@/lib/player/engine";

export type UsePlayerOptions = {
  getAccessToken: () => Promise<string | null>;
  apiBaseUrl?: string;
};

const INITIAL_STATE: PlaybackSnapshot = {
  songId: null,
  version: null,
  status: "idle",
  qualityCap: "auto",
  currentTime: 0,
  duration: 0,
  volume: 1,
  currentBitrateKbps: null,
  maxBitrateKbps: null,
  error: null,
};

export function usePlayer(options: UsePlayerOptions) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const engineRef = useRef<PlaybackEngine | null>(null);
  const accessTokenProviderRef = useRef(options.getAccessToken);
  const [state, setState] = useState<PlaybackSnapshot>(INITIAL_STATE);

  accessTokenProviderRef.current = options.getAccessToken;

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;

    const engine = new PlaybackEngine(audio, {
      apiBaseUrl: options.apiBaseUrl,
      getAccessToken: () => accessTokenProviderRef.current(),
      onChange: setState,
    });
    engineRef.current = engine;
    return () => {
      engine.destroy();
      engineRef.current = null;
    };
  }, [options.apiBaseUrl]);

  const playSong = useCallback((songId: string, qualityCap?: PlaybackQualityCap) => {
    const engine = engineRef.current;
    if (engine) void engine.playSong(songId, qualityCap).catch((error: unknown) => {
      setState((previous) => ({
        ...previous,
        status: "error",
        error: error instanceof Error ? error.message : "Unable to start playback.",
      }));
    });
  }, []);

  const resume = useCallback(() => {
    void engineRef.current?.resume();
  }, []);

  const pause = useCallback(() => {
    engineRef.current?.pause();
  }, []);

  const togglePlayback = useCallback(() => {
    const engine = engineRef.current;
    if (!engine) return;
    if (engine.getSnapshot().status === "playing") engine.pause();
    else void engine.resume();
  }, []);

  const seek = useCallback((seconds: number) => {
    engineRef.current?.seek(seconds);
  }, []);

  const setVolume = useCallback((volume: number) => {
    engineRef.current?.setVolume(volume);
  }, []);

  const setQualityCap = useCallback((qualityCap: PlaybackQualityCap) => {
    void engineRef.current?.setQualityCap(qualityCap);
  }, []);

  const stop = useCallback(() => {
    engineRef.current?.stop();
  }, []);

  const clearError = useCallback(() => {
    engineRef.current?.clearError();
  }, []);

  return {
    audioRef,
    state,
    playSong,
    resume,
    pause,
    togglePlayback,
    seek,
    setVolume,
    setQualityCap,
    stop,
    clearError,
  };
}
