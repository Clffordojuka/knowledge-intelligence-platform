import assert from "node:assert/strict";
import test from "node:test";

import {
  PLATFORM_GATEWAY,
  derivePlatformInformation,
} from "../src/lib/settings/platform-information.ts";

function createObservation() {
  return {
    state: "observed",
    observation: {
      data: {
        status: "ok",
        service: "Knowledge Intelligence Platform",
        environment: "development",
      },
      httpStatus: 200,
      correlationId: "kip-settings-test-001",
      elapsedMs: 25.4,
      checkedAt: "2026-12-28T07:30:00.000Z",
    },
  };
}

test("exposes only the relative application gateway namespace", () => {
  assert.equal(PLATFORM_GATEWAY, "/api/kip");

  assert.ok(!PLATFORM_GATEWAY.includes("://"));
});

test("does not fabricate metadata before verification", () => {
  assert.deepEqual(
    derivePlatformInformation(undefined, false),
    { state: "not_checked" },
  );
});

test("represents an active connection check", () => {
  assert.deepEqual(
    derivePlatformInformation(undefined, true),
    { state: "checking" },
  );
});

test("preserves verified service metadata and observation time", () => {
  assert.deepEqual(
    derivePlatformInformation(createObservation(), false),
    {
      state: "verified",
      service: "Knowledge Intelligence Platform",
      environment: "development",
      checkedAt: "2026-12-28T07:30:00.000Z",
    },
  );
});

test("does not retain unexpected backend fields", () => {
  const probe = createObservation();

  probe.observation.data.internalField = "unexpected";
  probe.observation.data.providerConfiguration = {
    internal: "unexpected",
  };

  const information = derivePlatformInformation(
    probe,
    false,
  );

  assert.deepEqual(
    Object.keys(information).sort(),
    [
      "checkedAt",
      "environment",
      "service",
      "state",
    ],
  );
});

test("does not expose failed health observation details", () => {
  const information = derivePlatformInformation(
    {
      state: "failed",
      failure: {
        message: "Internal error details",
      },
    },
    false,
  );

  assert.deepEqual(
    information,
    { state: "unavailable" },
  );
});

test("does not display stale metadata after a query failure", () => {
  assert.deepEqual(
    derivePlatformInformation(
      createObservation(),
      false,
      true,
    ),
    { state: "unavailable" },
  );
});

test("prioritizes an active check over previous observations", () => {
  assert.deepEqual(
    derivePlatformInformation(
      createObservation(),
      true,
      true,
    ),
    { state: "checking" },
  );
});
