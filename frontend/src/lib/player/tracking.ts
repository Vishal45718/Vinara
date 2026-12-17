import type { ClientPlaybackEvent, PlaybackEventType } from "./events";

export function createUuid(): string {
  if (typeof globalThis.crypto !== "undefined" && typeof globalThis.crypto.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }
  // Fallback RFC4122 v4 formatting when crypto.randomUUID is unavailable in a test runtime.
  const hex = () => Math.floor(Math.random() * 16).toString(16);
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    if (ch === "x") return hex();
    const v = (Math.floor(Math.random() * 16) & 0x3) | 0x8;
    return v.toString(16);
  });
}

export interface TrackSessionMeta {
  songId: string;
  version: number;
  bitrateKbps: number;
  positionMs: number;
  startedAtMs: number | null;
  accumulatedPlayedMs: number;
  startEmitted: boolean;
  terminated: boolean;
}

export class PlaybackSessionTracker {
  private readonly sessionId: string;
  private readonly now: () => number;
  private readonly uuid: () => string;
  private active: TrackSessionMeta | null = null;

  constructor(options: { sessionId?: string; now?: () => number; uuid?: () => string } = {}) {
    this.now = options.now ?? (() => Date.now());
    this.uuid = options.uuid ?? createUuid;
    this.sessionId = options.sessionId ?? this.uuid();
  }

  getSessionId(): string {
    return this.sessionId;
  }

  getActiveSongId(): string | null {
    return this.active?.songId ?? null;
  }

  beginTrack(songId: string, version = 1, bitrateKbps = 128): ClientPlaybackEvent | null {
    let skipEvent: ClientPlaybackEvent | null = null;
    if (this.active && !this.active.terminated && this.active.songId !== songId) {
      skipEvent = this.finish("skip");
    } else if (this.active && this.active.songId === songId && !this.active.terminated) {
      return null;
    }

    this.active = {
      songId,
      version: Math.max(1, version),
      bitrateKbps: Math.max(1, bitrateKbps),
      positionMs: 0,
      startedAtMs: null,
      accumulatedPlayedMs: 0,
      startEmitted: false,
      terminated: false,
    };
    return skipEvent;
  }

  updateStreamMetadata(songId: string, version: number | null, bitrateKbps: number | null): void {
    if (!this.active || this.active.songId !== songId) return;
    if (version && version >= 1) {
      this.active.version = version;
    }
    if (bitrateKbps && bitrateKbps >= 1) {
      this.active.bitrateKbps = Math.round(bitrateKbps);
    }
  }

  updatePositionSeconds(seconds: number): void {
    if (!this.active || !Number.isFinite(seconds) || seconds < 0) return;
    this.active.positionMs = Math.round(seconds * 1000);
  }

  markPlaying(): ClientPlaybackEvent | null {
    if (!this.active || this.active.terminated) return null;
    if (this.active.startedAtMs === null) {
      this.active.startedAtMs = this.now();
    }
    if (!this.active.startEmitted) {
      this.active.startEmitted = true;
      return this.buildEvent("start");
    }
    return null;
  }

  markPaused(): void {
    if (!this.active || this.active.terminated) return;
    this.flushElapsed();
  }

  finish(eventType: Extract<PlaybackEventType, "complete" | "skip" | "stop">): ClientPlaybackEvent | null {
    if (!this.active || this.active.terminated) return null;
    this.flushElapsed();
    this.active.terminated = true;
    // Only emit complete/skip/stop if playback actually started (or accumulated > 0 ms) unless explicitly skipping/completing started track.
    if (!this.active.startEmitted && this.active.accumulatedPlayedMs === 0) {
      this.active = null;
      return null;
    }
    const event = this.buildEvent(eventType);
    this.active = null;
    return event;
  }

  private flushElapsed(): void {
    if (!this.active || this.active.startedAtMs === null) return;
    const delta = Math.max(0, this.now() - this.active.startedAtMs);
    this.active.accumulatedPlayedMs += delta;
    this.active.startedAtMs = null;
  }

  private buildEvent(eventType: PlaybackEventType): ClientPlaybackEvent {
    const active = this.active!;
    return {
      client_event_id: this.uuid(),
      song_id: active.songId,
      version: active.version,
      event_type: eventType,
      position_ms: Math.max(0, active.positionMs),
      played_ms: Math.max(0, Math.round(active.accumulatedPlayedMs)),
      bitrate_kbps: Math.max(1, active.bitrateKbps),
      session_id: this.sessionId,
      occurred_at: new Date(this.now()).toISOString(),
    };
  }
}

export function shouldIgnorePlayerShortcut(target: EventTarget | null): boolean {
  if (!target || typeof target !== "object") return false;
  const el = target as { tagName?: string; isContentEditable?: boolean };
  if (el.isContentEditable) return true;
  const tag = el.tagName?.toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || tag === "BUTTON" || tag === "A";
}
