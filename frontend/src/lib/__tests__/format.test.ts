import assert from "node:assert/strict";
import test from "node:test";
import { formatAlbumType, formatDuration, reorderItems } from "../format";

test("formatDuration formats milliseconds and handles null or non-positive values", () => {
  assert.equal(formatDuration(null), "--:--");
  assert.equal(formatDuration(0), "--:--");
  assert.equal(formatDuration(-500), "--:--");
  assert.equal(formatDuration(65_000), "1:05");
  assert.equal(formatDuration(185_999), "3:05");
});

test("formatAlbumType formats known album types cleanly", () => {
  assert.equal(formatAlbumType("album"), "Album");
  assert.equal(formatAlbumType("single"), "Single");
  assert.equal(formatAlbumType("ep"), "EP");
  assert.equal(formatAlbumType("compilation"), "Compilation");
});

test("reorderItems moves an element cleanly and ignores out-of-range moves", () => {
  assert.deepEqual(reorderItems(["a", "b", "c"], 0, 2), ["b", "c", "a"]);
  assert.deepEqual(reorderItems(["a", "b", "c"], 2, 0), ["c", "a", "b"]);
  assert.deepEqual(reorderItems(["a", "b", "c"], 1, 1), ["a", "b", "c"]);
  assert.deepEqual(reorderItems(["a", "b", "c"], -1, 1), ["a", "b", "c"]);
  assert.deepEqual(reorderItems(["a", "b", "c"], 0, 5), ["a", "b", "c"]);
});
