import assert from "node:assert/strict";
import test from "node:test";
import {
  INITIAL_QUEUE_STATE,
  getCurrentTrack,
  getNextTrack,
  hasNext,
  hasPrevious,
  queueReducer,
  type QueueTrack,
} from "../queue";

const TRACKS: QueueTrack[] = [
  { id: "s1", title: "Track One", artistName: "Artist A", durationMs: 180_000 },
  { id: "s2", title: "Track Two", artistName: "Artist B", durationMs: 200_000 },
  { id: "s3", title: "Track Three", artistName: "Artist C", durationMs: 220_000 },
];

test("SET_QUEUE initializes items and currentIndex", () => {
  const state = queueReducer(INITIAL_QUEUE_STATE, { type: "SET_QUEUE", items: TRACKS, startIndex: 1 });
  assert.equal(state.items.length, 3);
  assert.equal(state.currentIndex, 1);
  assert.equal(getCurrentTrack(state)?.id, "s2");
  assert.equal(getNextTrack(state)?.id, "s3");
});

test("NEXT and PREVIOUS respect repeat=off and repeat=all", () => {
  let state = queueReducer(INITIAL_QUEUE_STATE, { type: "SET_QUEUE", items: TRACKS, startIndex: 2 });
  assert.equal(hasNext(state), false);
  assert.equal(hasPrevious(state), true);

  // At end with repeat=off -> stays at 2
  state = queueReducer(state, { type: "NEXT" });
  assert.equal(state.currentIndex, 2);

  // Cycle repeat to "all" -> wraps to 0
  state = queueReducer(state, { type: "CYCLE_REPEAT" });
  assert.equal(state.repeat, "all");
  assert.equal(hasNext(state), true);
  state = queueReducer(state, { type: "NEXT" });
  assert.equal(state.currentIndex, 0);

  // Previous at 0 with repeat=all -> wraps to 2
  state = queueReducer(state, { type: "PREVIOUS" });
  assert.equal(state.currentIndex, 2);
});

test("CYCLE_REPEAT cycles off -> all -> one -> off and getNextTrack reflects repeat=one", () => {
  let state = queueReducer(INITIAL_QUEUE_STATE, { type: "SET_QUEUE", items: TRACKS, startIndex: 0 });
  state = queueReducer(state, { type: "CYCLE_REPEAT" });
  assert.equal(state.repeat, "all");
  state = queueReducer(state, { type: "CYCLE_REPEAT" });
  assert.equal(state.repeat, "one");
  assert.equal(getNextTrack(state)?.id, "s1");
  state = queueReducer(state, { type: "CYCLE_REPEAT" });
  assert.equal(state.repeat, "off");
});

test("TOGGLE_SHUFFLE produces deterministic order with rng and preserves current track", () => {
  const deterministicRng = () => 0;
  let state = queueReducer(INITIAL_QUEUE_STATE, { type: "SET_QUEUE", items: TRACKS, startIndex: 1 });
  state = queueReducer(state, { type: "TOGGLE_SHUFFLE", rng: deterministicRng });
  assert.equal(state.shuffle, true);
  assert.equal(state.shuffleOrder[0], 1);
  assert.equal(state.shuffleOrder.length, 3);
  assert.equal(getCurrentTrack(state)?.id, "s2");
});

test("ENQUEUE, PLAY_NEXT, REORDER, REMOVE_AT, and CLEAR maintain valid indices", () => {
  let state = queueReducer(INITIAL_QUEUE_STATE, { type: "SET_QUEUE", items: TRACKS.slice(0, 2), startIndex: 0 });
  state = queueReducer(state, { type: "ENQUEUE", track: TRACKS[2]! });
  assert.deepEqual(
    state.items.map((t) => t.id),
    ["s1", "s2", "s3"],
  );

  const extra: QueueTrack = { id: "s4", title: "Track Four" };
  state = queueReducer(state, { type: "PLAY_NEXT", track: extra });
  assert.deepEqual(
    state.items.map((t) => t.id),
    ["s1", "s4", "s2", "s3"],
  );

  // Move current track (0) to index 2
  state = queueReducer(state, { type: "REORDER", fromIndex: 0, toIndex: 2 });
  assert.equal(state.currentIndex, 2);
  assert.equal(getCurrentTrack(state)?.id, "s1");

  // Remove index 0 (before currentIndex)
  state = queueReducer(state, { type: "REMOVE_AT", index: 0 });
  assert.equal(state.currentIndex, 1);
  assert.equal(getCurrentTrack(state)?.id, "s1");

  state = queueReducer(state, { type: "CLEAR" });
  assert.equal(state.items.length, 0);
  assert.equal(state.currentIndex, -1);
});
