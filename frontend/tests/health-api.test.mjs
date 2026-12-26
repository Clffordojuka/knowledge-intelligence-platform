import test from "node:test";
import assert from "node:assert/strict";

import {
  ApiError,
  requestJson,
} from "../src/lib/api/client.ts";

import {
  decodeLivenessResponse,
  decodeReadinessResponse,
} from "../src/lib/api/decoders/health.ts";

import {
  getLiveness,
  getReadiness,
} from "../src/lib/api/health.ts";

const liveness = {
  status: "ok",
  service: "Knowledge Intelligence Platform",
  environment: "development",
};

const readiness = {
  ...liveness,
  status: "ready",
  dependencies: {
    postgres: "healthy",
    qdrant: "healthy",
  },
};

function degraded(postgres, qdrant) {
  return {
    ...readiness,
    status: "not_ready",
    dependencies: { postgres, qdrant },
  };
}

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json",
      "X-Correlation-ID": "kip-health-test-001",
    },
  });
}

async function withFetch(fetcher, run) {
  const originalFetch = globalThis.fetch;

  globalThis.fetch = fetcher;

  try {
    return await run();
  }
  finally {
    globalThis.fetch = originalFetch;
  }
}

test("decodes a valid liveness response", () => {
  assert.deepEqual(
    decodeLivenessResponse(liveness, 200),
    liveness,
  );
});

test("rejects invalid liveness status or HTTP status", () => {
  assert.throws(() =>
    decodeLivenessResponse(liveness, 503),
  );

  assert.throws(() =>
    decodeLivenessResponse({
      ...liveness,
      status: "healthy",
    }, 200),
  );
});

test("rejects invalid service metadata", () => {
  for (const invalid of [null, "", " ", 42]) {
    assert.throws(() =>
      decodeLivenessResponse({
        ...liveness,
        service: invalid,
      }, 200),
    );
  }
});

test("decodes ready dependencies", () => {
  assert.deepEqual(
    decodeReadinessResponse(readiness, 200),
    readiness,
  );
});

test("decodes PostgreSQL degradation", () => {
  const payload = degraded("unavailable", "healthy");

  assert.deepEqual(
    decodeReadinessResponse(payload, 503),
    payload,
  );
});

test("decodes Qdrant degradation and both unavailable", () => {
  for (const payload of [
    degraded("healthy", "unavailable"),
    degraded("unavailable", "unavailable"),
  ]) {
    assert.deepEqual(
      decodeReadinessResponse(payload, 503),
      payload,
    );
  }
});

test("rejects inconsistent readiness HTTP status", () => {
  assert.throws(() =>
    decodeReadinessResponse(readiness, 503),
  );

  assert.throws(() =>
    decodeReadinessResponse(
      degraded("unavailable", "healthy"),
      200,
    ),
  );
});

test("rejects inconsistent dependency status", () => {
  assert.throws(() =>
    decodeReadinessResponse({
      ...readiness,
      status: "not_ready",
    }, 503),
  );
});

test("requires both supported dependency statuses", () => {
  assert.throws(() =>
    decodeReadinessResponse({
      ...readiness,
      dependencies: {
        postgres: "healthy",
      },
    }, 200),
  );

  assert.throws(() =>
    decodeReadinessResponse({
      ...readiness,
      dependencies: {
        postgres: "unknown",
        qdrant: "healthy",
      },
    }, 200),
  );
});

test("does not retain unexpected backend fields", () => {
  assert.deepEqual(
    decodeReadinessResponse({
      ...readiness,
      internal_diagnostics: "example",
      dependencies: {
        ...readiness.dependencies,
        other: "healthy",
      },
    }, 200),
    readiness,
  );
});

test("requests liveness through the gateway with metadata", async () => {
  await withFetch(
    async (path, options) => {
      assert.equal(path, "/api/kip/health");
      assert.equal(options.method, "GET");
      assert.equal(options.cache, "no-store");
      assert.equal(options.credentials, "same-origin");
      assert.equal(options.headers.get("Accept"), "application/json");
      assert.equal("acceptedStatuses" in options, false);

      return jsonResponse(liveness);
    },
    async () => {
      const result = await getLiveness();

      assert.deepEqual(result.data, liveness);
      assert.equal(result.httpStatus, 200);
      assert.equal(result.correlationId, "kip-health-test-001");
      assert.ok(result.elapsedMs >= 0);
      assert.ok(Number.isFinite(Date.parse(result.checkedAt)));
    },
  );
});

test("accepts validated readiness HTTP 503 responses", async () => {
  const payload = degraded("healthy", "unavailable");

  await withFetch(
    async (path) => {
      assert.equal(path, "/api/kip/health/ready");

      return jsonResponse(payload, 503);
    },
    async () => {
      const result = await getReadiness();

      assert.deepEqual(result.data, payload);
      assert.equal(result.httpStatus, 503);
      assert.equal(result.correlationId, "kip-health-test-001");
    },
  );
});

test("preserves default API error handling for HTTP 503", async () => {
  await withFetch(
    async () => jsonResponse({}, 503),
    async () => {
      await assert.rejects(
        requestJson("/questions/ask", {
          decode: () => {
            throw new Error("Decoder must not run.");
          },
        }),
        (error) =>
          error instanceof ApiError &&
          error.kind === "http" &&
          error.status === 503,
      );
    },
  );
});

test("rejects generic HTTP 503 bodies as readiness measurements", async () => {
  await withFetch(
    async () => jsonResponse({
      detail: "Service unavailable",
    }, 503),
    async () => {
      await assert.rejects(
        getReadiness(),
        (error) =>
          error instanceof ApiError &&
          error.kind === "invalid_response" &&
          error.status === 503 &&
          error.correlationId === "kip-health-test-001",
      );
    },
  );
});

test("rejects malformed JSON readiness responses", async () => {
  await withFetch(
    async () => new Response("not-json", {
      status: 503,
      headers: {
        "Content-Type": "application/json",
      },
    }),
    async () => {
      await assert.rejects(
        getReadiness(),
        (error) =>
          error instanceof ApiError &&
          error.kind === "invalid_response",
      );
    },
  );
});

test("rejects unexpected HTTP error statuses", async () => {
  await withFetch(
    async () => jsonResponse({}, 502),
    async () => {
      await assert.rejects(
        getReadiness(),
        (error) =>
          error instanceof ApiError &&
          error.kind === "http" &&
          error.status === 502,
      );
    },
  );
});

test("preserves network failure semantics", async () => {
  await withFetch(
    async () => {
      throw new TypeError("Fetch failed.");
    },
    async () => {
      await assert.rejects(
        getReadiness(),
        (error) =>
          error instanceof ApiError &&
          error.kind === "network",
      );
    },
  );
});

test("propagates cancellation without converting it into an outage", async () => {
  const controller = new AbortController();

  controller.abort();

  await withFetch(
    async (path, options) => {
      assert.equal(options.signal, controller.signal);

      throw controller.signal.reason;
    },
    async () => {
      await assert.rejects(
        getReadiness(controller.signal),
        (error) => error === controller.signal.reason,
      );
    },
  );
});
