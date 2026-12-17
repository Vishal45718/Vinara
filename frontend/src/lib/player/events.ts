export type PlaybackEventType = "start" | "complete" | "skip" | "stop";

export type ClientPlaybackEvent = {
  client_event_id: string;
  song_id: string;
  version: number;
  event_type: PlaybackEventType;
  position_ms: number;
  played_ms: number;
  bitrate_kbps: number;
  session_id: string;
  occurred_at: string;
};

export type EventBufferOptions = {
  apiBaseUrl?: string;
  getAccessToken: () => Promise<string | null>;
  maxBatchSize?: number;
  storageKey?: string;
  fetchImpl?: typeof fetch;
};

const DEFAULT_STORAGE_KEY = "sonara_playback_event_buffer";
const DEFAULT_MAX_BATCH_SIZE = 50;

export class PlaybackEventBuffer {
  private readonly apiBaseUrl: string;
  private readonly getAccessToken: () => Promise<string | null>;
  private readonly maxBatchSize: number;
  private readonly storageKey: string;
  private readonly fetchImpl: typeof fetch;
  private queue: ClientPlaybackEvent[] = [];
  private flushing = false;

  constructor(options: EventBufferOptions) {
    this.apiBaseUrl = (options.apiBaseUrl ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1").replace(
      /\/$/,
      "",
    );
    this.getAccessToken = options.getAccessToken;
    this.maxBatchSize = Math.min(options.maxBatchSize ?? DEFAULT_MAX_BATCH_SIZE, DEFAULT_MAX_BATCH_SIZE);
    this.storageKey = options.storageKey ?? DEFAULT_STORAGE_KEY;
    this.fetchImpl = options.fetchImpl ?? ((input, init) => fetch(input, init));
    this.restore();
  }

  enqueue(event: ClientPlaybackEvent): void {
    this.queue.push(event);
    this.persist();
  }

  size(): number {
    return this.queue.length;
  }

  async flush(): Promise<boolean> {
    if (this.flushing || this.queue.length === 0) return true;
    const token = await this.getAccessToken();
    if (!token) return false;

    this.flushing = true;
    try {
      while (this.queue.length > 0) {
        const batch = this.queue.slice(0, this.maxBatchSize);
        const fetchFn = this.fetchImpl;
        const response = await fetchFn(`${this.apiBaseUrl}/playback/events`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ events: batch }),
        });

        if (!response.ok) {
          // Keep events buffered for retry on transient/offline failures.
          return false;
        }
        this.queue = this.queue.slice(batch.length);
        this.persist();
      }
      return true;
    } catch {
      return false;
    } finally {
      this.flushing = false;
    }
  }

  private persist(): void {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem(this.storageKey, JSON.stringify(this.queue));
    } catch {
      // Ignore storage quota errors; in-memory queue remains active.
    }
  }

  private restore(): void {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(this.storageKey);
      if (!raw) return;
      const parsed = JSON.parse(raw) as unknown;
      if (Array.isArray(parsed)) {
        this.queue = parsed as ClientPlaybackEvent[];
      }
    } catch {
      this.queue = [];
    }
  }
}
