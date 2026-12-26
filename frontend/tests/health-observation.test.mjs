import test from "node:test";
import assert from "node:assert/strict";

import { ApiError } from "../src/lib/api/client.ts";

import {
  HEALTH_REQUEST_TIMEOUT_MS,
  HEALTH_REFRESH_INTERVAL_MS,
  runHealthProbe,
  deriveLivenessStatus,
  deriveReadinessStatus,
  deriveDependencyStatus,
  healthFailureMessage,
} from "../src/lib/health/health-observation.ts";

const liveness = {
  data: {
    status: "ok",
    service: "Knowledge Intelligence Platform",
    environment: "development",
  },
  httpStatus: 200,
  correlationId: "kip-health-001",
  elapsedMs: 120,
  checkedAt: "2026-12-26T08:00:00.000Z",
};

const readiness = {
  ...liveness,
  data: {
    ...liveness.data,
    status: "ready",
    dependencies: {
      postgres: "healthy",
      qdrant: "healthy",
    },
  },
};

const degraded = {
  ...readiness,
  httpStatus: 503,
  data: {
    ...readiness.data,
    status: "not_ready",
    dependencies: {
      postgres: "healthy",
      qdrant: "unavailable",
    },
  },
};

const observed = (observation) => ({
  state: "observed",
  observation,
});

const failed = (kind = "network") => ({
  state: "failed",
  failure: {
    kind,
    httpStatus: null,
    correlationId: null,
    elapsedMs: 100,
    checkedAt: "2026-12-26T08:00:00.000Z",
  },
});

test("uses conservative health check timing defaults", () => {
  assert.equal(HEALTH_REQUEST_TIMEOUT_MS, 30_000);
  assert.equal(HEALTH_REFRESH_INTERVAL_MS, 60_000);
});

test("preserves a successful observation", async () => {
  const result = await runHealthProbe(async (signal) => {
    assert.ok(signal instanceof AbortSignal);
    assert.equal(signal.aborted, false);

    return liveness;
  });

  assert.deepEqual(result, observed(liveness));
});

test("preserves validated degraded readiness observations", async () => {
  const result = await runHealthProbe(
    async () => degraded,
  );

  assert.deepEqual(result, observed(degraded));
});

test("preserves HTTP failure metadata", async () => {
  const result = await runHealthProbe(async () => {
    throw new ApiError("Example HTTP error.", {
      kind: "http",
      status: 502,
      correlationId: "kip-health-error-001",
    });
  });

  assert.equal(result.state, "failed");
  assert.equal(result.failure.kind, "http");
  assert.equal(result.failure.httpStatus, 502);
  assert.equal(
    result.failure.correlationId,
    "kip-health-error-001",
  );
  assert.ok(result.failure.elapsedMs >= 0);
  assert.ok(Number.isFinite(Date.parse(result.failure.checkedAt)));
});

test("preserves network failure classification", async () => {
  const result = await runHealthProbe(async () => {
    throw new ApiError("Connection failed.", {
      kind: "network",
    });
  });

  assert.equal(result.state, "failed");
  assert.equal(result.failure.kind, "network");
  assert.equal(result.failure.httpStatus, null);
});

test("preserves invalid response classification", async () => {
  const result = await runHealthProbe(async () => {
    throw new ApiError("Invalid response.", {
      kind: "invalid_response",
      status: 503,
    });
  });

  assert.equal(result.failure.kind, "invalid_response");
  assert.equal(result.failure.httpStatus, 503);
});

test("does not expose unexpected exception messages", async () => {
  const result = await runHealthProbe(async () => {
    throw new Error("Internal exception detail.");
  });

  assert.equal(result.failure.kind, "unexpected");

  assert.equal(
    JSON.stringify(result).includes("Internal exception detail."),
    false,
  );
});

test("enforces a deadline even when a request does not settle", async () => {
  let requestSignal;

  const result = await runHealthProbe(
    (signal) => {
      requestSignal = signal;

      return new Promise(() => {});
    },
    undefined,
    10,
  );

  assert.equal(result.state, "failed");
  assert.equal(result.failure.kind, "timeout");
  assert.equal(requestSignal.aborted, true);
  assert.equal(result.failure.httpStatus, null);
});

test("does not start a check with an already cancelled signal", async () => {
  const controller = new AbortController();

  controller.abort();

  let called = false;

  await assert.rejects(
    runHealthProbe(
      async () => {
        called = true;

        return liveness;
      },
      controller.signal,
    ),
    (error) => error === controller.signal.reason,
  );

  assert.equal(called, false);
});

test("propagates cancellation during an active check", async () => {
  const controller = new AbortController();

  let requestSignal;

  const pending = runHealthProbe(
    (signal) => {
      requestSignal = signal;

      return new Promise(() => {});
    },
    controller.signal,
  );

  await Promise.resolve();

  controller.abort();

  await assert.rejects(
    pending,
    (error) => error === controller.signal.reason,
  );

  assert.equal(requestSignal.aborted, true);
});

test("does not interpret transport cancellation as a failure", async () => {
  const error = new DOMException(
    "Request cancelled.",
    "AbortError",
  );

  await assert.rejects(
    runHealthProbe(async () => {
      throw error;
    }),
    (received) => received === error,
  );
});

test("rejects invalid request deadlines", async () => {
  await assert.rejects(
    runHealthProbe(
      async () => liveness,
      undefined,
      0,
    ),
    RangeError,
  );
});

test("derives liveness display states", () => {
  assert.equal(
    deriveLivenessStatus(undefined),
    "not_checked",
  );

  assert.equal(
    deriveLivenessStatus(observed(liveness)),
    "available",
  );

  assert.equal(
    deriveLivenessStatus(failed()),
    "unknown",
  );

  assert.equal(
    deriveLivenessStatus(observed(liveness), true),
    "checking",
  );
});

test("derives readiness display states", () => {
  assert.equal(
    deriveReadinessStatus(undefined),
    "not_checked",
  );

  assert.equal(
    deriveReadinessStatus(observed(readiness)),
    "ready",
  );

  assert.equal(
    deriveReadinessStatus(observed(degraded)),
    "not_ready",
  );

  assert.equal(
    deriveReadinessStatus(failed("timeout")),
    "unknown",
  );
});

test("derives independently reported dependency statuses", () => {
  assert.equal(
    deriveDependencyStatus(observed(degraded), "postgres"),
    "healthy",
  );

  assert.equal(
    deriveDependencyStatus(observed(degraded), "qdrant"),
    "unavailable",
  );
});

test("never fabricates dependency availability after a failure", () => {
  for (const kind of [
    "network",
    "http",
    "invalid_response",
    "timeout",
    "unexpected",
  ]) {
    assert.equal(
      deriveDependencyStatus(failed(kind), "postgres"),
      "unknown",
    );

    assert.equal(
      deriveDependencyStatus(failed(kind), "qdrant"),
      "unknown",
    );
  }
});

test("identifies dependencies being checked", () => {
  assert.equal(
    deriveDependencyStatus(undefined, "postgres"),
    "not_checked",
  );

  assert.equal(
    deriveDependencyStatus(observed(readiness), "postgres", true),
    "checking",
  );
});

test("provides safe user-facing failure messages", () => {
  assert.equal(
    healthFailureMessage(failed("timeout").failure),
    "The health check exceeded its request deadline.",
  );

  assert.equal(
    healthFailureMessage(failed("network").failure),
    "The health endpoint could not be reached.",
  );
});
