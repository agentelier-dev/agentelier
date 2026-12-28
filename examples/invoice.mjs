// ABOUTME: Displays an invoice due date supplied by the API as a calendar date.
// ABOUTME: Reproduces a one-day shift when the user's time zone is west of UTC.
import assert from "node:assert/strict";
import test from "node:test";

function dueDate(isoDate) {
  return new Date(isoDate).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

test("a May 1 invoice stays due on May 1", () => {
  assert.equal(dueDate("2026-05-01"), "May 1");
});
