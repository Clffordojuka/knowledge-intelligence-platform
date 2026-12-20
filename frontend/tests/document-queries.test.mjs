import assert from "node:assert/strict";
import { test } from "node:test";

import {
  MutationObserver,
  QueryClient,
  skipToken,
} from "@tanstack/react-query";

import { ApiError } from "../src/lib/api/client.ts";

import {
  documentKeys,
  documentListQueryOptions,
  documentDetailQueryOptions,
  shouldRetryDocumentQuery,
  invalidateDocumentQueries,
  uploadDocumentMutationOptions,
  retryIndexingMutationOptions,
} from "../src/lib/queries/documents.ts";

const documentId = "4e17706a-531f-408c-94d0-3ee92507c70b";

const anotherDocumentId =
  "39f24466-e953-4a02-af45-6c0b98fde37e";

const document = {
  id: documentId,
  filename: "policy.txt",
  content_type: "text/plain",
  file_size_bytes: 1024,
  status: "completed",
  indexing_status: "completed",
  created_at: "2026-12-20T10:00:00Z",
  chunk_count: 3,
};

const detail = {
  ...document,
  updated_at: "2026-12-20T10:05:00Z",
  page_count: 1,
  extracted_char_count: 1024,
};

function jsonResponse(payload, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json",
    },
  });
}

function createQueryClient(t) {
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        gcTime: Infinity,
        retryDelay: 0,
      },
      mutations: {
        gcTime: Infinity,
      },
    },
  });

  t.after(() => client.clear());

  return client;
}

function seedDocumentCaches(client) {
  const keys = {
    firstPage: documentKeys.list({
      limit: 5,
      offset: 0,
    }),
    secondPage: documentKeys.list({
      limit: 5,
      offset: 5,
    }),
    selectedDetail: documentKeys.detail(documentId),
    otherDetail: documentKeys.detail(anotherDocumentId),
    unrelated: ["health"],
  };

  client.setQueryData(keys.firstPage, {
    items: [document],
    total: 14,
    limit: 5,
    offset: 0,
  });

  client.setQueryData(keys.secondPage, {
    items: [],
    total: 14,
    limit: 5,
    offset: 5,
  });

  client.setQueryData(keys.selectedDetail, detail);

  client.setQueryData(keys.otherDetail, {
    ...detail,
    id: anotherDocumentId,
  });

  client.setQueryData(keys.unrelated, {
    status: "ok",
  });

  return keys;
}

function assertInvalidated(
  client,
  queryKey,
  expected,
) {
  const state = client.getQueryState(queryKey);

  assert.ok(state);
  assert.equal(state.isInvalidated, expected);
}

test("document list keys normalize default pagination", () => {
  assert.deepEqual(
    documentKeys.list(),
    documentKeys.list({
      limit: 25,
      offset: 0,
    }),
  );

  assert.deepEqual(
    documentKeys.list(),
    ["documents", "list", { limit: 25, offset: 0 }],
  );
});

test("document keys distinguish pages and normalize UUID casing", () => {
  assert.notDeepEqual(
    documentKeys.list({ limit: 5, offset: 0 }),
    documentKeys.list({ limit: 5, offset: 5 }),
  );

  assert.deepEqual(
    documentKeys.detail(documentId),
    documentKeys.detail(documentId.toUpperCase()),
  );

  assert.notDeepEqual(
    documentKeys.detail(documentId),
    documentKeys.detail(anotherDocumentId),
  );
});

test("document detail queries are disabled without a selection", () => {
  const options = documentDetailQueryOptions(null);

  assert.equal(options.queryFn, skipToken);

  assert.deepEqual(
    options.queryKey,
    ["documents", "detail", null],
  );
});

test("document list options preserve previous page data", () => {
  const options = documentListQueryOptions();

  const previousData = {
    items: [document],
    total: 14,
    limit: 25,
    offset: 0,
  };

  assert.equal(options.staleTime, 30_000);

  assert.equal(
    options.placeholderData(previousData),
    previousData,
  );
});

test("document list queries retrieve and reuse fresh cached data", async (t) => {
  const client = createQueryClient(t);

  const payload = {
    items: [document],
    total: 14,
    limit: 5,
    offset: 0,
  };

  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async (url, options) => {
      assert.equal(
        url,
        "/api/kip/documents?limit=5&offset=0",
      );

      assert.ok(options.signal instanceof AbortSignal);

      return jsonResponse(payload);
    },
  );

  const options = documentListQueryOptions({
    limit: 5,
    offset: 0,
  });

  assert.deepEqual(
    await client.fetchQuery(options),
    payload,
  );

  assert.deepEqual(
    await client.fetchQuery(options),
    payload,
  );

  assert.equal(fetchMock.mock.callCount(), 1);

  assert.deepEqual(
    client.getQueryData(options.queryKey),
    payload,
  );
});

test("document detail queries populate the correct cache entry", async (t) => {
  const client = createQueryClient(t);

  t.mock.method(globalThis, "fetch", async (url) => {
    assert.equal(
      url,
      `/api/kip/documents/${documentId}`,
    );

    return jsonResponse(detail);
  });

  const result = await client.fetchQuery(
    documentDetailQueryOptions(documentId),
  );

  assert.deepEqual(result, detail);

  assert.deepEqual(
    client.getQueryData(
      documentKeys.detail(documentId),
    ),
    detail,
  );
});

test("document query retry policy accepts only transient failures", () => {
  const networkError = new ApiError(
    "Connection failed",
    { kind: "network" },
  );

  assert.equal(
    shouldRetryDocumentQuery(0, networkError),
    true,
  );

  assert.equal(
    shouldRetryDocumentQuery(1, networkError),
    false,
  );

  for (const status of [500, 502, 503, 504]) {
    assert.equal(
      shouldRetryDocumentQuery(
        0,
        new ApiError("Temporary failure", {
          kind: "http",
          status,
        }),
      ),
      true,
    );
  }

  for (const status of [400, 401, 403, 404, 409, 422, 429]) {
    assert.equal(
      shouldRetryDocumentQuery(
        0,
        new ApiError("Request failed", {
          kind: "http",
          status,
        }),
      ),
      false,
    );
  }

  assert.equal(
    shouldRetryDocumentQuery(
      0,
      new ApiError("Invalid response", {
        kind: "invalid_response",
      }),
    ),
    false,
  );

  assert.equal(
    shouldRetryDocumentQuery(
      0,
      new Error("Unexpected application error"),
    ),
    false,
  );
});

test("document queries retry a transient failure once", async (t) => {
  const client = createQueryClient(t);

  let attempts = 0;

  const payload = {
    items: [document],
    total: 1,
    limit: 25,
    offset: 0,
  };

  t.mock.method(globalThis, "fetch", async () => {
    attempts += 1;

    if (attempts === 1) {
      return jsonResponse(
        { detail: "Service unavailable" },
        503,
      );
    }

    return jsonResponse(payload);
  });

  assert.deepEqual(
    await client.fetchQuery({
      ...documentListQueryOptions(),
      retryDelay: 0,
    }),
    payload,
  );

  assert.equal(attempts, 2);
});

test("document detail queries do not retry HTTP 404 failures", async (t) => {
  const client = createQueryClient(t);

  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () =>
      jsonResponse(
        { detail: "Document not found." },
        404,
      ),
  );

  await assert.rejects(
    client.fetchQuery(
      documentDetailQueryOptions(documentId),
    ),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.status, 404);

      return true;
    },
  );

  assert.equal(fetchMock.mock.callCount(), 1);
});

test("document invalidation targets all lists and the selected detail", async (t) => {
  const client = createQueryClient(t);

  const keys = seedDocumentCaches(client);

  await invalidateDocumentQueries(
    client,
    documentId,
  );

  assertInvalidated(client, keys.firstPage, true);
  assertInvalidated(client, keys.secondPage, true);
  assertInvalidated(client, keys.selectedDetail, true);

  assertInvalidated(client, keys.otherDetail, false);
  assertInvalidated(client, keys.unrelated, false);
});

test("successful upload invalidates document lists and affected details", async (t) => {
  const client = createQueryClient(t);

  const keys = seedDocumentCaches(client);

  const file = new File(
    ["Sample policy content."],
    "policy.txt",
    { type: "text/plain" },
  );

  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(document, 201),
  );

  const observer = new MutationObserver(
    client,
    uploadDocumentMutationOptions(client),
  );

  assert.deepEqual(
    await observer.mutate(file),
    document,
  );

  assertInvalidated(client, keys.firstPage, true);
  assertInvalidated(client, keys.secondPage, true);
  assertInvalidated(client, keys.selectedDetail, true);

  assertInvalidated(client, keys.otherDetail, false);
  assertInvalidated(client, keys.unrelated, false);
});

test("failed upload refreshes lists without automatically retrying", async (t) => {
  const client = createQueryClient(t);

  const keys = seedDocumentCaches(client);

  const file = new File(
    ["Sample policy content."],
    "policy.txt",
    { type: "text/plain" },
  );

  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () =>
      jsonResponse(
        { detail: "Temporary failure" },
        503,
      ),
  );

  const observer = new MutationObserver(
    client,
    uploadDocumentMutationOptions(client),
  );

  await assert.rejects(
    observer.mutate(file),
    ApiError,
  );

  assert.equal(fetchMock.mock.callCount(), 1);

  assertInvalidated(client, keys.firstPage, true);
  assertInvalidated(client, keys.secondPage, true);

  assertInvalidated(client, keys.selectedDetail, false);
  assertInvalidated(client, keys.unrelated, false);
});

test("successful retry indexing refreshes lists and the selected detail", async (t) => {
  const client = createQueryClient(t);

  const keys = seedDocumentCaches(client);

  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(document),
  );

  const observer = new MutationObserver(
    client,
    retryIndexingMutationOptions(client),
  );

  assert.deepEqual(
    await observer.mutate(documentId),
    document,
  );

  assertInvalidated(client, keys.firstPage, true);
  assertInvalidated(client, keys.secondPage, true);
  assertInvalidated(client, keys.selectedDetail, true);

  assertInvalidated(client, keys.otherDetail, false);
  assertInvalidated(client, keys.unrelated, false);
});

test("failed retry indexing still refreshes affected queries without retrying", async (t) => {
  const client = createQueryClient(t);

  const keys = seedDocumentCaches(client);

  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () =>
      jsonResponse(
        { detail: "Indexing failed." },
        503,
      ),
  );

  const observer = new MutationObserver(
    client,
    retryIndexingMutationOptions(client),
  );

  await assert.rejects(
    observer.mutate(documentId),
    ApiError,
  );

  assert.equal(fetchMock.mock.callCount(), 1);

  assertInvalidated(client, keys.firstPage, true);
  assertInvalidated(client, keys.secondPage, true);
  assertInvalidated(client, keys.selectedDetail, true);

  assertInvalidated(client, keys.otherDetail, false);
  assertInvalidated(client, keys.unrelated, false);
});
