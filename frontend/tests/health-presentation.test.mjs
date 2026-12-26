import test from "node:test";
import assert from "node:assert/strict";

import {
  HEALTH_STATUS_PRESENTATION,
  formatHealthLatency,
  formatHealthTimestamp,
} from "../src/lib/health/health-presentation.ts";

test("distinguishes healthy and degraded states", () => {
  assert.equal(
    HEALTH_STATUS_PRESENTATION.ready.tone,
    "success",
  );

  assert.equal(
    HEALTH_STATUS_PRESENTATION.not_ready.tone,
    "warning",
  );

  assert.equal(
    HEALTH_STATUS_PRESENTATION.unavailable.tone,
    "danger",
  );
});

test("does not present unknown states as confirmed outages", () => {
  assert.equal(
    HEALTH_STATUS_PRESENTATION.unknown.tone,
    "neutral",
  );

  assert.equal(
    HEALTH_STATUS_PRESENTATION.unknown.label,
    "Unknown",
  );
});

test("distinguishes checking from an unchecked state", () => {
  assert.equal(
    HEALTH_STATUS_PRESENTATION.checking.label,
    "Checking",
  );

  assert.equal(
    HEALTH_STATUS_PRESENTATION.not_checked.label,
    "Not checked",
  );
});

test("formats health latency in milliseconds", () => {
  assert.equal(formatHealthLatency(390.9513), "390.95 ms");
  assert.equal(formatHealthLatency(0), "0 ms");
});

test("formats longer health latency in seconds", () => {
  assert.equal(formatHealthLatency(7116.18), "7.12 s");
  assert.equal(formatHealthLatency(1000), "1 s");
});

test("does not fabricate unavailable latency measurements", () => {
  for (const value of [null, undefined, -1, NaN, Infinity]) {
    assert.equal(
      formatHealthLatency(value),
      "Not measured",
    );
  }
});

test("formats observation timestamps explicitly in UTC", () => {
  assert.equal(
    formatHealthTimestamp("2026-12-26T12:07:16.378Z"),
    "2026-12-26 12:07:16 UTC",
  );
});

test("distinguishes missing and invalid timestamps", () => {
  assert.equal(formatHealthTimestamp(null), "Not checked");
  assert.equal(
    formatHealthTimestamp("invalid"),
    "Not recorded",
  );
});
