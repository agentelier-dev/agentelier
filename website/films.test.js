// ABOUTME: Covers media probes, scrubbing, resume validation and range errors.
// ABOUTME: Simulates the static host returning an entire MP4 even for a range request.
import { test } from "node:test";
import assert from "node:assert/strict";
import worker from "./films.js";

const env = {
  ASSETS: {
    fetch: () =>
      new Response("abcdefghij", {
        headers: {
          "Content-Length": "10",
          "Content-Type": "video/mp4",
          ETag: '"original"',
        },
      }),
  },
};
for (const [range, status, body, contentRange, validator] of [
  ["0-1", 206, "ab", "bytes 0-1/10"],
  ["0-", 206, "abcdefghij", "bytes 0-9/10"],
  ["6-", 206, "ghij", "bytes 6-9/10", '"original"'],
  ["8-18", 206, "ij", "bytes 8-9/10"],
  ["-3", 206, "hij", "bytes 7-9/10"],
  ["10-", 416, "", "bytes */10"],
  ["2-1", 416, "", "bytes */10"],
  ["3-6", 200, "abcdefghij", null, '"other"'],
  ["0-1,4-5", 200, "abcdefghij", null],
  [null, 200, "abcdefghij", null],
]) {
  test(range ?? "complete film", async () => {
    const headers = new Headers();
    if (range) headers.set("Range", "bytes=" + range);
    if (validator) headers.set("If-Range", validator);
    const response = await worker.fetch(
      new Request("https://agentelier.dev/films/worktrees.mp4", { headers }),
      env,
    );
    assert.equal(response.status, status);
    assert.equal(response.headers.get("Accept-Ranges"), "bytes");
    assert.equal(response.headers.get("Content-Range"), contentRange);
    assert.equal(await response.text(), body);
  });
}

test("seek when the asset binding omits Content-Length", async () => {
  const request = new Request("https://agentelier.dev/films/handover.mp4", {
    headers: { Range: "bytes=3-5" },
  });
  const result = await worker.fetch(request, {
    ASSETS: {
      fetch: () =>
        new Response("abcdefghij", {
          headers: { "Content-Type": "video/mp4" },
        }),
    },
  });
  assert.equal(result.status, 206);
  assert.equal(result.headers.get("Content-Range"), "bytes 3-5/10");
  assert.equal(await result.text(), "def");
});
