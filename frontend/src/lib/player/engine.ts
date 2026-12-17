import { API_BASE_URL } from "@/lib/api";
import type { HlsPlaybackAdapter } from "./hls";

export type PlaybackQualityCap = "auto" | 64 | 128 | 320;
export type PlaybackStatus = "idle" | "loading" | "playing" | "paused" | "ended" | "error";

export type StreamUrlResponse = {
  song_id: string;
  version: number;
  protocol: "hls";
  manifest_url: string;
  expires_at: string;
  qualities: Array<{ bitrate_kbps: number }>;
  max_quality_kbps: number;
};

export type PlaybackSnapshot = {
  songId: string | null;
  version: number | null;
  status: PlaybackStatus;
  qualityCap: PlaybackQualityCap;
  currentTime: number;
  duration: number;
  volume: number;
  currentBitrateKbps: number | null;
  maxBitrateKbps: number | null;
  error: string | null;
};

export type PlaybackEngineOptions = {
  getAccessToken: () => Promise<string | null>;
  apiBaseUrl?: string;
  refreshMarginMs?: number;
  onChange?: (snapshot: PlaybackSnapshot) => void;
};

const HLS_MIME_TYPE = "application/vnd.apple.mpegurl";
const DEFAULT_REFRESH_MARGIN_MS = 30_000;

export class PlaybackEngine {
  private readonly audio: HTMLAudioElement;
  private readonly options: PlaybackEngineOptions;
  private adapter: HlsPlaybackAdapter | null = null;
  private refreshTimer: ReturnType<typeof setTimeout> | null = null;
  private requestController: AbortController | null = null;
  private generation = 0;
  private destroyed = false;
  private currentBitrateKbps: number | null = null;
  private maxBitrateKbps: number | null = null;
  private state: PlaybackSnapshot = {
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

  private readonly onTimeUpdate = () => this.updateMediaSnapshot();
  private readonly onDurationChange = () => this.updateMediaSnapshot();
  private readonly onVolumeChange = () => this.updateMediaSnapshot();
  private readonly onPlaying = () => this.update({ status: "playing", error: null });
  private readonly onPause = () => {
    if (!this.audio.ended && !this.destroyed) this.update({ status: "paused" });
  };
  private readonly onEnded = () => this.update({ status: "ended" });
  private readonly onMediaError = () => this.fail("Audio playback failed in this browser.");

  constructor(audio: HTMLAudioElement, options: PlaybackEngineOptions) {
    this.audio = audio;
    this.options = options;
    this.audio.addEventListener("timeupdate", this.onTimeUpdate);
    this.audio.addEventListener("durationchange", this.onDurationChange);
    this.audio.addEventListener("volumechange", this.onVolumeChange);
    this.audio.addEventListener("playing", this.onPlaying);
    this.audio.addEventListener("pause", this.onPause);
    this.audio.addEventListener("ended", this.onEnded);
    this.audio.addEventListener("error", this.onMediaError);
  }

  getSnapshot(): PlaybackSnapshot {
    return { ...this.state };
  }

  async playSong(songId: string, qualityCap: PlaybackQualityCap = this.state.qualityCap): Promise<void> {
    this.ensureUsable();
    this.generation += 1;
    this.update({ songId, version: null, status: "loading", qualityCap, error: null, currentTime: 0 });
    await this.loadManifest(this.generation, false);
  }

  stop(): void {
    if (this.destroyed) return;
    this.generation += 1;
    this.clearRefreshTimer();
    this.requestController?.abort();
    this.requestController = null;
    this.clearSource();
    this.update({
      songId: null,
      version: null,
      status: "idle",
      currentTime: 0,
      duration: 0,
      currentBitrateKbps: null,
      maxBitrateKbps: null,
      error: null,
    });
  }

  clearError(): void {
    if (this.destroyed || this.state.error === null) return;
    this.update({
      error: null,
      status: this.state.status === "error" ? (this.state.songId ? "paused" : "idle") : this.state.status,
    });
  }

  async resume(): Promise<void> {
    this.ensureUsable();
    try {
      await this.audio.play();
    } catch {
      this.fail("Playback was blocked. Press Play to try again.");
    }
  }

  pause(): void {
    if (!this.destroyed) this.audio.pause();
  }

  seek(seconds: number): void {
    if (this.destroyed || !Number.isFinite(seconds)) return;
    const duration = Number.isFinite(this.audio.duration) ? this.audio.duration : 0;
    this.audio.currentTime = Math.max(0, Math.min(seconds, duration || seconds));
    this.updateMediaSnapshot();
  }

  setVolume(volume: number): void {
    if (this.destroyed || !Number.isFinite(volume)) return;
    this.audio.volume = Math.max(0, Math.min(volume, 1));
  }

  async setQualityCap(qualityCap: PlaybackQualityCap): Promise<void> {
    if (this.destroyed) return;
    if (qualityCap === this.state.qualityCap) return;
    this.update({ qualityCap });
    if (this.state.songId) {
      this.generation += 1;
      await this.loadManifest(this.generation, true);
    }
  }

  destroy(): void {
    if (this.destroyed) return;
    this.destroyed = true;
    this.generation += 1;
    this.clearRefreshTimer();
    this.requestController?.abort();
    this.requestController = null;
    this.clearSource();
    this.audio.removeEventListener("timeupdate", this.onTimeUpdate);
    this.audio.removeEventListener("durationchange", this.onDurationChange);
    this.audio.removeEventListener("volumechange", this.onVolumeChange);
    this.audio.removeEventListener("playing", this.onPlaying);
    this.audio.removeEventListener("pause", this.onPause);
    this.audio.removeEventListener("ended", this.onEnded);
    this.audio.removeEventListener("error", this.onMediaError);
  }

  private async loadManifest(generation: number, preservePlayback: boolean): Promise<void> {
    const songId = this.state.songId;
    if (!songId) return;
    const resumeAt = preservePlayback ? this.audio.currentTime : 0;
    const wasPlaying = preservePlayback && !this.audio.paused;
    this.requestController?.abort();
    const abortController = new AbortController();
    this.requestController = abortController;
    this.clearRefreshTimer();

    try {
      const token = await this.options.getAccessToken();
      if (!token) throw new Error("Sign in to play this song.");
      const stream = await this.fetchStream(songId, token, abortController.signal);
      if (this.isStale(generation)) return;

      this.clearSource();
      this.maxBitrateKbps = Math.min(
        stream.max_quality_kbps,
        this.state.qualityCap === "auto" ? stream.max_quality_kbps : this.state.qualityCap,
      );
      this.update({
        version: stream.version,
        maxBitrateKbps: this.maxBitrateKbps,
        currentBitrateKbps: null,
      });
      await this.attachStream(stream, generation, resumeAt);
      if (this.isStale(generation)) return;
      this.scheduleRefresh(stream.expires_at, generation);
      this.update({ status: wasPlaying ? "loading" : "paused", error: null });
      if (wasPlaying || !preservePlayback) await this.resume();
    } catch (error) {
      if (this.isStale(generation) || abortController.signal.aborted) return;
      this.fail(error instanceof Error ? error.message : "Unable to load this song.");
    }
  }

  private async fetchStream(
    songId: string,
    token: string,
    signal: AbortSignal,
  ): Promise<StreamUrlResponse> {
    const baseUrl = this.options.apiBaseUrl ?? API_BASE_URL;
    const endpoint = new URL(
      `/api/v1/songs/${encodeURIComponent(songId)}/stream`,
      baseUrl,
    );
    endpoint.searchParams.set("quality", String(this.state.qualityCap));
    const response = await fetch(endpoint, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
      signal,
    });
    if (!response.ok) {
      const payload: unknown = await response.json().catch(() => null);
      const message = getApiErrorMessage(payload);
      throw new Error(message ?? `Unable to authorize playback (${response.status}).`);
    }
    const payload: unknown = await response.json();
    return parseStreamResponse(payload);
  }

  private async attachStream(
    stream: StreamUrlResponse,
    generation: number,
    resumeAt: number,
  ): Promise<void> {
    const nativeHls = this.audio.canPlayType(HLS_MIME_TYPE) !== "";
    if (nativeHls) {
      this.audio.src = stream.manifest_url;
      this.audio.load();
      this.restorePositionOnMetadata(resumeAt, generation);
      return;
    }

    const { attachHlsJs, canUseHlsJs } = await import("./hls");
    if (this.isStale(generation)) return;
    if (!canUseHlsJs()) throw new Error("This browser does not support HLS playback.");

    const adapter = attachHlsJs(this.audio, stream.manifest_url, this.maxBitrateKbps ?? 128, {
      onBitrateChange: (currentBitrateKbps) =>
        this.update({ currentBitrateKbps }),
      onError: (message) => this.fail(message),
    });
    this.adapter = adapter;
    await adapter.ready;
    if (this.isStale(generation)) return;
    this.restorePositionOnMetadata(resumeAt, generation);
  }

  private restorePositionOnMetadata(seconds: number, generation: number): void {
    if (seconds <= 0) return;
    if (this.audio.readyState >= HTMLMediaElement.HAVE_METADATA) {
      this.seek(seconds);
      return;
    }
    const restore = () => {
      if (!this.isStale(generation)) this.seek(seconds);
    };
    this.audio.addEventListener("loadedmetadata", restore, { once: true });
  }

  private scheduleRefresh(expiresAt: string, generation: number): void {
    const expiresAtMs = Date.parse(expiresAt);
    if (!Number.isFinite(expiresAtMs)) {
      this.fail("The stream URL has an invalid expiry time.");
      return;
    }
    const margin = this.options.refreshMarginMs ?? DEFAULT_REFRESH_MARGIN_MS;
    const delay = Math.max(250, expiresAtMs - Date.now() - margin);
    this.refreshTimer = setTimeout(() => {
      if (!this.isStale(generation)) void this.loadManifest(generation, true);
    }, delay);
  }

  private clearSource(): void {
    this.adapter?.destroy();
    this.adapter = null;
    this.audio.pause();
    this.audio.removeAttribute("src");
    this.audio.load();
  }

  private clearRefreshTimer(): void {
    if (this.refreshTimer !== null) clearTimeout(this.refreshTimer);
    this.refreshTimer = null;
  }

  private updateMediaSnapshot(): void {
    this.update({
      currentTime: Number.isFinite(this.audio.currentTime) ? this.audio.currentTime : 0,
      duration: Number.isFinite(this.audio.duration) ? this.audio.duration : 0,
      volume: this.audio.volume,
    });
  }

  private update(values: Partial<PlaybackSnapshot>): void {
    if (this.destroyed) return;
    if (Object.hasOwn(values, "currentBitrateKbps")) {
      this.currentBitrateKbps = values.currentBitrateKbps ?? null;
    }
    if (Object.hasOwn(values, "maxBitrateKbps")) {
      this.maxBitrateKbps = values.maxBitrateKbps ?? null;
    }
    this.state = {
      ...this.state,
      ...values,
      currentBitrateKbps: this.currentBitrateKbps,
      maxBitrateKbps: this.maxBitrateKbps,
    };
    this.options.onChange?.({ ...this.state });
  }

  private fail(message: string): void {
    this.update({ status: "error", error: message });
  }

  private ensureUsable(): void {
    if (this.destroyed) throw new Error("Playback engine has been destroyed.");
  }

  private isStale(generation: number): boolean {
    return this.destroyed || generation !== this.generation;
  }
}

function parseStreamResponse(payload: unknown): StreamUrlResponse {
  if (!payload || typeof payload !== "object") {
    throw new Error("The streaming service returned an invalid response.");
  }
  const value = payload as Partial<StreamUrlResponse>;
  if (
    value.protocol !== "hls" ||
    typeof value.song_id !== "string" ||
    typeof value.manifest_url !== "string" ||
    typeof value.expires_at !== "string" ||
    typeof value.max_quality_kbps !== "number" ||
    !Array.isArray(value.qualities)
  ) {
    throw new Error("The streaming service returned an invalid response.");
  }
  return value as StreamUrlResponse;
}

function getApiErrorMessage(payload: unknown): string | null {
  if (!payload || typeof payload !== "object") return null;
  const error = (payload as { error?: unknown }).error;
  if (!error || typeof error !== "object") return null;
  const message = (error as { message?: unknown }).message;
  return typeof message === "string" ? message : null;
}
