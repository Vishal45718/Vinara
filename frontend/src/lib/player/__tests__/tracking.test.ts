import assert from "node:assert/strict";
import test from "node:test";
import { PlaybackEventBuffer, type ClientPlaybackEvent } from "../events";
import { PlaybackSessionTracker, shouldIgnorePlayerShortcut } from "../tracking";

test("PlaybackSessionTracker emits start, complete, skip, and stop with accurate played_ms", () => {
  let clock = 1_000;
  let seq = 0;
  const tracker = new PlaybackSessionTracker({
    sessionId: "00000000-0000-4000-8000-000000000001",
    now: () => clock,
    uuid: () => `00000000-0000-4000-8000-00000000010${++seq}`,
  });

  assert.equal(tracker.beginTrack("song-1", 2, 128), null);
  const startEvent = tracker.markPlaying();
  assert.ok(startEvent);
  assert.equal(startEvent.event_type, "start");
  assert.equal(startEvent.version, 2);
  assert.equal(startEvent.bitrate_kbps, 128);
  assert.equal(startEvent.played_ms, 0);

  // Subsequent markPlaying while already started does not emit duplicate start.
  assert.equal(tracker.markPlaying(), null);

  // Play for 5 seconds, pause for 3 seconds, resume for 4 seconds.
  clock += 5_000;
  tracker.markPaused();
  clock += 3_000;
  assert.equal(tracker.markPlaying(), null);
  clock += 4_000;
  tracker.updatePositionSeconds(9.5);
  tracker.updateStreamMetadata("song-1", 3, 320);

  const completeEvent = tracker.finish("complete");
  assert.ok(completeEvent);
  assert.equal(completeEvent.event_type, "complete");
  assert.equal(completeEvent.played_ms, 9_000);
  assert.equal(completeEvent.position_ms, 9_500);
  assert.equal(completeEvent.version, 3);
  assert.equal(completeEvent.bitrate_kbps, 320);

  // Switching to song-3 before song-2 completes emits skip for song-2.
  assert.equal(tracker.beginTrack("song-2", 1, 64), null);
  assert.equal(tracker.markPlaying()?.event_type, "start");
  clock += 2_500;
  const skipEvent = tracker.beginTrack("song-3", 1, 128);
  assert.ok(skipEvent);
  assert.equal(skipEvent.song_id, "song-2");
  assert.equal(skipEvent.event_type, "skip");
  assert.equal(skipEvent.played_ms, 2_500);

  // Clearing before song-3 starts emits no stop event; once started, emits stop.
  assert.equal(tracker.finish("stop"), null);
  assert.equal(tracker.beginTrack("song-4", 1, 128), null);
  assert.equal(tracker.markPlaying()?.event_type, "start");
  clock += 1_200;
  const stopEvent = tracker.finish("stop");
  assert.equal(stopEvent?.event_type, "stop");
  assert.equal(stopEvent?.played_ms, 1_200);
});

test("PlaybackEventBuffer batches events to /playback/events and retains on failure", async () => {
  const sentBatches: ClientPlaybackEvent[][] = [];
  let failNext = true;

  const mockFetch: typeof fetch = async (_input, init) => {
    const body = JSON.parse(String(init?.body)) as { events: ClientPlaybackEvent[] };
    if (failNext) {
      failNext = false;
      return new Response(null, { status: 503 });
    }
    sentBatches.push(body.events);
    return new Response(JSON.stringify({ accepted: body.events.length, duplicates: 0, rejected: [] }), {
      status: 202,
      headers: { "Content-Type": "application/json" },
    });
  };

  const buffer = new PlaybackEventBuffer({
    apiBaseUrl: "http://localhost:8000/api/v1",
    getAccessToken: async () => "token-1",
    fetchImpl: mockFetch,
  });

  const tracker = new PlaybackSessionTracker({ sessionId: "00000000-0000-4000-8000-000000000002" });
  tracker.beginTrack("song-1", 1, 128);
  const ev = tracker.markPlaying();
  assert.ok(ev);
  buffer.enqueue(ev);

  assert.equal(await buffer.flush(), false);
  assert.equal(buffer.size(), 1);

  assert.equal(await buffer.flush(), true);
  assert.equal(buffer.size(), 0);
  assert.equal(sentBatches.length, 1);
  assert.equal(sentBatches[0]?.[0]?.song_id, "song-1");
});

test("shouldIgnorePlayerShortcut protects interactive form elements and buttons", () => {
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "INPUT" } as unknown as EventTarget), true);
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "textarea" } as unknown as EventTarget), true);
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "SELECT" } as unknown as EventTarget), true);
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "BUTTON" } as unknown as EventTarget), true);
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "A" } as unknown as EventTarget), true);
  assert.equal(
    shouldIgnorePlayerShortcut({ tagName: "DIV", isContentEditable: true } as unknown as EventTarget),
    true,
  );
  assert.equal(shouldIgnorePlayerShortcut({ tagName: "BODY" } as unknown as EventTarget), false);
});
