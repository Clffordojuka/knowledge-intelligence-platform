import assert from "node:assert/strict";
import { test } from "node:test";

import { ApiError } from "../src/lib/api/client.ts";

import {
  listDocuments,
  getDocument,
  uploadDocument,
  retryDocumentIndexing,
} from "../src/lib/api/documents.ts";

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

test("listDocuments applies default pagination", async (t) => {
  const payload = {
    items: [document],
    total: 14,
    limit: 25,
    offset: 0,
  };

  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(
      url,
      "/api/kip/documents?limit=25&offset=0",
    );

    assert.equal(options.method, "GET");

    return jsonResponse(payload);
  });

  assert.deepEqual(await listDocuments(), payload);
});

test("listDocuments forwards pagination and cancellation signals", async (t) => {
  const controller = new AbortController();

  const payload = {
    items: [document],
    total: 14,
    limit: 5,
    offset: 5,
  };

  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(
      url,
      "/api/kip/documents?limit=5&offset=5",
    );

    assert.equal(options.signal, controller.signal);

    return jsonResponse(payload);
  });

  assert.deepEqual(
    await listDocuments(
      { limit: 5, offset: 5 },
      controller.signal,
    ),
    payload,
  );
});

test("listDocuments rejects invalid pagination before fetching", async (t) => {
  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () => {
      throw new Error("Unexpected network request");
    },
  );

  for (const params of [
    { limit: 0 },
    { limit: 101 },
    { limit: 1.5 },
    { offset: -1 },
    { offset: 2.5 },
  ]) {
    await assert.rejects(
      listDocuments(params),
      RangeError,
    );
  }

  assert.equal(fetchMock.mock.callCount(), 0);
});

test("getDocument retrieves and decodes detail metadata", async (t) => {
  const controller = new AbortController();

  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(
      url,
      `/api/kip/documents/${documentId}`,
    );

    assert.equal(options.method, "GET");
    assert.equal(options.signal, controller.signal);

    return jsonResponse(detail);
  });

  assert.deepEqual(
    await getDocument(documentId, controller.signal),
    detail,
  );
});

test("getDocument rejects a mismatched response identifier", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse({
      ...detail,
      id: anotherDocumentId,
    }),
  );

  await assert.rejects(
    getDocument(documentId),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");

      return true;
    },
  );
});

test("getDocument preserves backend not-found errors", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(
      { detail: "Document not found." },
      404,
    ),
  );

  await assert.rejects(
    getDocument(documentId),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 404);
      assert.equal(error.message, "Document not found.");

      return true;
    },
  );
});

test("document operations reject invalid identifiers before fetching", async (t) => {
  const fetchMock = t.mock.method(
    globalThis,
    "fetch",
    async () => {
      throw new Error("Unexpected network request");
    },
  );

  await assert.rejects(
    getDocument("../health"),
    TypeError,
  );

  await assert.rejects(
    retryDocumentIndexing("invalid-uuid"),
    TypeError,
  );

  assert.equal(fetchMock.mock.callCount(), 0);
});

test("uploadDocument sends the original file using multipart form data", async (t) => {
  const controller = new AbortController();

  const originalFile = new File(
    ["Internal policy content."],
    "policy.txt",
    { type: "text/plain" },
  );

  const uploadedDocument = {
    ...document,
    file_size_bytes: originalFile.size,
    indexing_status: "failed",
  };

  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/kip/documents");
    assert.equal(options.method, "POST");
    assert.equal(options.signal, controller.signal);

    assert.ok(options.body instanceof FormData);

    assert.equal(
      options.headers.has("Content-Type"),
      false,
    );

    const file = options.body.get("file");

    assert.ok(file instanceof File);
    assert.equal(file.name, originalFile.name);
    assert.equal(file.type, originalFile.type);
    assert.equal(file.size, originalFile.size);

    assert.equal(
      await file.text(),
      "Internal policy content.",
    );

    return jsonResponse(uploadedDocument, 201);
  });

  assert.deepEqual(
    await uploadDocument(
      originalFile,
      controller.signal,
    ),
    uploadedDocument,
  );
});

test("uploadDocument preserves duplicate-document conflicts", async (t) => {
  const file = new File(
    ["Duplicate policy content."],
    "policy.txt",
    { type: "text/plain" },
  );

  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(
      { detail: "A document with identical content already exists." },
      409,
    ),
  );

  await assert.rejects(
    uploadDocument(file),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "http");
      assert.equal(error.status, 409);

      return true;
    },
  );
});

test("retryDocumentIndexing sends a POST for the selected document", async (t) => {
  const controller = new AbortController();

  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(
      url,
      `/api/kip/documents/${documentId}/index`,
    );

    assert.equal(options.method, "POST");
    assert.equal(options.body, undefined);
    assert.equal(options.signal, controller.signal);

    return jsonResponse(document);
  });

  assert.deepEqual(
    await retryDocumentIndexing(
      documentId,
      controller.signal,
    ),
    document,
  );
});

test("retryDocumentIndexing rejects a mismatched response identifier", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse({
      ...document,
      id: anotherDocumentId,
    }),
  );

  await assert.rejects(
    retryDocumentIndexing(documentId),
    (error) => {
      assert.ok(error instanceof ApiError);
      assert.equal(error.kind, "invalid_response");

      return true;
    },
  );
});
