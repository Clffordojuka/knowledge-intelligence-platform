import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ApiError,
  requestJson,
} from "../src/lib/api/client.ts";

const identity = (value) => value;

function jsonResponse(
  payload,
  { status = 200, headers = {} } = {},
) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json",
      ...headers,
    },
  });
}

test("decodes successful JSON responses through the gateway", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(
      url,
      "/api/kip/documents?limit=5&offset=0",
    );

    assert.equal(options.method, "GET");
    assert.equal(
      options.headers.get("Accept"),
      "application/json",
    );
    assert.equal(options.cache, "no-store");
    assert.equal(options.credentials, "same-origin");

    return jsonResponse({ total: 14 });
  });

  const result = await requestJson(
    "/documents?limit=5&offset=0",
    {
      method: "GET",
      decode: (payload) => payload.total,
    },
  );

  assert.equal(result, 14);
});

test("preserves custom request headers and supports JSON subtypes", async (t) => {
  t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(
      options.headers.get("X-Correlation-ID"),
      "frontend-test-001",
    );

    assert.equal(
      options.headers.get("Accept"),
      "application/problem+json",
    );

    return new Response('{"status":"ok"}', {
      headers: {
        "Content-Type": "application/problem+json",
      },
    });
  });

  const result = await requestJson("/health", {
    headers: {
      "X-Correlation-ID": "frontend-test-001",
      Accept: "application/problem+json",
    },
    decode: identity,
  });

  assert.deepEqual(result, { status: "ok" });
});

test("preserves HTTP 404 details and correlation IDs", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(
      { detail: "Document not found." },
      {
        status: 404,
        headers: {
          "X-Correlation-ID": "missing-document-001",
        },
      },
    ),
  );

  await assert.rejects(
    requestJson("/documents/missing", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 404);
      assert.equal(error.message, "Document not found.");
      assert.equal(
        error.correlationId,
        "missing-document-001",
      );

      return true;
    },
  );
});

test("extracts HTTP 422 field errors without raw inputs", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(
      {
        detail: [
          {
            type: "greater_than_equal",
            loc: ["query", "limit"],
            msg: "Input should be greater than or equal to 1",
            input: 0,
          },
        ],
      },
      { status: 422 },
    ),
  );

  await assert.rejects(
    requestJson("/documents?limit=0", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 422);

      assert.deepEqual(error.issues, [
        {
          field: "query.limit",
          message: "Input should be greater than or equal to 1",
        },
      ]);

      return true;
    },
  );
});

test("handles non-JSON HTTP 500 gateway errors", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response("<html>Internal Server Error</html>", {
      status: 500,
      headers: {
        "Content-Type": "text/html",
      },
    }),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 500);
      assert.equal(
        error.message,
        "The backend could not complete the request. Please try again.",
      );

      return true;
    },
  );
});

test("does not expose internal HTTP 500 details", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(
      {
        detail: "Internal database connection exception",
      },
      { status: 500 },
    ),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 500);
      assert.ok(
        !error.message.includes("database connection"),
      );

      return true;
    },
  );
});

test("classifies failed fetch requests as network errors", async (t) => {
  let attempts = 0;

  t.mock.method(globalThis, "fetch", async () => {
    attempts += 1;

    throw new TypeError("Failed to fetch");
  });

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "network");
      assert.equal(error.status, undefined);

      return true;
    },
  );

  assert.equal(attempts, 1);
});

test("rejects malformed JSON in successful responses", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response("{", {
      status: 200,
      headers: {
        "Content-Type": "application/json",
      },
    }),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");
      assert.equal(error.status, 200);

      return true;
    },
  );
});

test("preserves HTTP errors when error JSON is malformed", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response("{", {
      status: 503,
      headers: {
        "Content-Type": "application/json",
      },
    }),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 503);
      assert.equal(
        error.message,
        "The backend service is temporarily unavailable.",
      );

      return true;
    },
  );
});

test("rejects unexpected successful response formats", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    new Response("<html>Unexpected page</html>", {
      headers: {
        "Content-Type": "text/html",
      },
    }),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: identity,
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");
      assert.equal(error.status, 200);

      return true;
    },
  );
});

test("classifies decoder failures as invalid responses", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse({ unexpected: true }),
  );

  await assert.rejects(
    requestJson("/documents", {
      decode: () => {
        throw new Error("Invalid document contract");
      },
    }),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");
      assert.equal(error.status, 200);

      return true;
    },
  );
});

test("preserves request cancellation", async (t) => {
  const controller = new AbortController();

  controller.abort();

  t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.signal, controller.signal);
    assert.equal(options.signal.aborted, true);

    throw options.signal.reason;
  });

  await assert.rejects(
    requestJson("/documents", {
      signal: controller.signal,
      decode: identity,
    }),
    (error) => {
      assert.equal(error, controller.signal.reason);
      assert.equal(error.name, "AbortError");

      return true;
    },
  );
});

test("supports multipart uploads without forcing a content type", async (t) => {
  const formData = new FormData();

  formData.append("file", "Sample document content");

  t.mock.method(globalThis, "fetch", async (_url, options) => {
    assert.equal(options.method, "POST");
    assert.equal(options.body, formData);

    assert.equal(
      options.headers.has("Content-Type"),
      false,
    );

    return jsonResponse(
      { status: "completed" },
      { status: 201 },
    );
  });

  const result = await requestJson("/documents", {
    method: "POST",
    body: formData,
    decode: identity,
  });

  assert.deepEqual(result, { status: "completed" });
});
