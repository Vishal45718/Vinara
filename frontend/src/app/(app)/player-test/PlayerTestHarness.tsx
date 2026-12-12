"use client";

import { useRef, useState } from "react";
import { usePlayer } from "@/hooks/usePlayer";
import type { PlaybackQualityCap } from "@/lib/player/engine";

const QUALITY_CAPS: PlaybackQualityCap[] = ["auto", 64, 128, 320];

export function PlayerTestHarness() {
  const [songId, setSongId] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const accessTokenRef = useRef(accessToken);
  accessTokenRef.current = accessToken;

  const player = usePlayer({
    getAccessToken: async () => accessTokenRef.current || null,
  });

  const seekMaximum = Math.max(1, player.state.duration);

  return (
    <section className="mx-auto max-w-2xl rounded-tile border border-line bg-surface p-6">
      <h1 className="font-display text-2xl font-semibold">Playback engine harness</h1>
      <p className="mt-2 text-sm text-muted">
        Development-only controls for checking authorised HLS playback.
      </p>

      <form
        className="mt-6 grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          player.playSong(songId.trim());
        }}
      >
        <label className="grid gap-1 text-sm text-muted">
          Song ID
          <input
            autoComplete="off"
            className="rounded-control border border-line bg-raised px-3 py-2 text-content placeholder:text-faint"
            onChange={(event) => setSongId(event.target.value)}
            required
            value={songId}
          />
        </label>
        <label className="grid gap-1 text-sm text-muted">
          Access token
          <input
            autoComplete="off"
            className="rounded-control border border-line bg-raised px-3 py-2 text-content placeholder:text-faint"
            onChange={(event) => setAccessToken(event.target.value)}
            required
            type="password"
            value={accessToken}
          />
        </label>
        <label className="grid max-w-xs gap-1 text-sm text-muted">
          Maximum quality
          <select
            className="rounded-control border border-line bg-raised px-3 py-2 text-content"
            onChange={(event) => player.setQualityCap(parseQualityCap(event.target.value))}
            value={player.state.qualityCap}
          >
            {QUALITY_CAPS.map((quality) => (
              <option key={quality} value={quality}>
                {quality === "auto" ? "Automatic" : `${quality} kbps`}
              </option>
            ))}
          </select>
        </label>
        <div className="flex flex-wrap gap-3">
          <button
            className="rounded-control bg-accent px-4 py-2 font-semibold text-on-accent hover:bg-accent-strong disabled:opacity-50"
            disabled={player.state.status === "loading"}
            type="submit"
          >
            Load and play
          </button>
          <button
            className="rounded-control border border-line px-4 py-2 text-content hover:bg-hover"
            onClick={player.togglePlayback}
            type="button"
          >
            {player.state.status === "playing" ? "Pause" : "Resume"}
          </button>
        </div>
      </form>

      <audio aria-label="Song audio" className="sr-only" preload="none" ref={player.audioRef} />

      <div className="mt-6 grid gap-3 border-t border-line pt-5 text-sm">
        <p role="status">Playback status: {player.state.status}</p>
        <p data-testid="quality-cap">
          Maximum bitrate: {player.state.maxBitrateKbps ?? "—"} kbps
        </p>
        <p data-testid="current-bitrate">
          Current rendition: {player.state.currentBitrateKbps ?? "—"} kbps
        </p>
        <label className="grid gap-1 text-muted">
          Position
          <input
            aria-label="Seek"
            max={seekMaximum}
            min={0}
            onChange={(event) => player.seek(Number(event.target.value))}
            step={0.1}
            type="range"
            value={Math.min(player.state.currentTime, seekMaximum)}
          />
        </label>
        <label className="grid gap-1 text-muted">
          Volume
          <input
            aria-label="Volume"
            max={1}
            min={0}
            onChange={(event) => player.setVolume(Number(event.target.value))}
            step={0.01}
            type="range"
            value={player.state.volume}
          />
        </label>
        {player.state.error ? <p role="alert" className="text-danger">{player.state.error}</p> : null}
      </div>
    </section>
  );
}

function parseQualityCap(value: string): PlaybackQualityCap {
  if (value === "64" || value === "128" || value === "320") return Number(value) as 64 | 128 | 320;
  return "auto";
}
