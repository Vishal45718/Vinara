import Hls, { ErrorTypes, Events } from "hls.js";

export type HlsPlaybackCallbacks = {
  onBitrateChange: (bitrateKbps: number | null) => void;
  onError: (message: string) => void;
};

export type HlsPlaybackAdapter = {
  ready: Promise<void>;
  destroy: () => void;
};

export function canUseHlsJs(): boolean {
  return Hls.isSupported();
}

export function attachHlsJs(
  media: HTMLMediaElement,
  manifestUrl: string,
  maxBitrateKbps: number,
  callbacks: HlsPlaybackCallbacks,
): HlsPlaybackAdapter {
  if (!Hls.isSupported()) {
    throw new Error("This browser cannot play HLS audio.");
  }

  const hls = new Hls({
    autoStartLoad: true,
    capLevelToPlayerSize: false,
    startLevel: -1,
  });
  let networkRecoveries = 0;
  let mediaRecoveries = 0;
  let destroyed = false;
  let resolveReady: () => void = () => undefined;
  let rejectReady: (error: Error) => void = () => undefined;
  let readySettled = false;
  const ready = new Promise<void>((resolve, reject) => {
    resolveReady = resolve;
    rejectReady = reject;
  });

  const applyCap = (capKbps: number) => {
    const eligibleLevels = hls.levels
      .map((level, index) => ({ bitrateKbps: level.bitrate / 1000, index }))
      .filter((level) => level.bitrateKbps <= capKbps);
    const capIndex = eligibleLevels.at(-1)?.index ?? 0;
    hls.autoLevelCapping = capIndex;
    if (hls.currentLevel > capIndex) {
      hls.nextAutoLevel = capIndex;
    }
  };

  hls.on(Events.MEDIA_ATTACHED, () => hls.loadSource(manifestUrl));
  hls.on(Events.MANIFEST_PARSED, () => {
    applyCap(maxBitrateKbps);
    readySettled = true;
    resolveReady();
  });
  hls.on(Events.LEVEL_SWITCHED, (_event, data) => {
    const level = hls.levels[data.level];
    callbacks.onBitrateChange(level ? Math.round(level.bitrate / 1000) : null);
  });
  hls.on(Events.ERROR, (_event, data) => {
    if (!data.fatal || destroyed) return;
    if (data.type === ErrorTypes.NETWORK_ERROR && networkRecoveries < 2) {
      networkRecoveries += 1;
      hls.startLoad();
      return;
    }
    if (data.type === ErrorTypes.MEDIA_ERROR && mediaRecoveries < 1) {
      mediaRecoveries += 1;
      hls.recoverMediaError();
      return;
    }
    if (!readySettled) {
      readySettled = true;
      rejectReady(new Error("The HLS manifest could not be loaded."));
    }
    callbacks.onError("The HLS stream could not be recovered.");
  });

  hls.attachMedia(media);

  return {
    ready,
    destroy: () => {
      destroyed = true;
      if (!readySettled) {
        readySettled = true;
        rejectReady(new Error("HLS playback was cancelled."));
      }
      callbacks.onBitrateChange(null);
      hls.destroy();
    },
  };
}
