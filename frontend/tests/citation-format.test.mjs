import assert from "node:assert/strict";
import test from "node:test";

import {
  formatCitationPageReference,
} from "../src/lib/assistant/citation-format.ts";

test("handles unavailable citation page metadata", () => {
  assert.equal(
    formatCitationPageReference(null, null),
    "Not available",
  );
});

test("formats a single citation page", () => {
  assert.equal(
    formatCitationPageReference(3, 3),
    "Page 3",
  );
});

test("formats an ordered citation page range", () => {
  assert.equal(
    formatCitationPageReference(3, 5),
    "Pages 3-5",
  );
});

test("preserves a known start page without guessing the end", () => {
  assert.equal(
    formatCitationPageReference(3, null),
    "Start page 3",
  );
});

test("preserves a known end page without guessing the start", () => {
  assert.equal(
    formatCitationPageReference(null, 5),
    "End page 5",
  );
});

test("rejects reversed citation page ranges", () => {
  assert.equal(
    formatCitationPageReference(5, 3),
    "Invalid page metadata",
  );
});

test("rejects non-positive citation page numbers", () => {
  assert.equal(
    formatCitationPageReference(0, 3),
    "Invalid page metadata",
  );

  assert.equal(
    formatCitationPageReference(1, -2),
    "Invalid page metadata",
  );
});

test("rejects fractional and non-finite page numbers", () => {
  for (const value of [1.5, Infinity, NaN]) {
    assert.equal(
      formatCitationPageReference(value, 3),
      "Invalid page metadata",
    );
  }
});
