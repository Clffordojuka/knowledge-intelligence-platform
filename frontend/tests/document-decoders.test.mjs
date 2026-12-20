import assert from "node:assert/strict";
import { test } from "node:test";

import {
  decodeDocumentResponse,
  decodeDocumentListResponse,
  decodeDocumentDetailResponse,
} from "../src/lib/api/decoders/documents.ts";

const document = {
  id: "4e17706a-531f-408c-94d0-3ee92507c70b",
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

test("decodes document metadata and excludes unexpected fields", () => {
  const result = decodeDocumentResponse({
    ...document,
    storage_path: "/internal/storage/policy.txt",
    sha256: "internal-hash",
  });

  assert.deepEqual(result, document);
});

test("rejects malformed document identifiers", () => {
  assert.throws(
    () =>
      decodeDocumentResponse({
        ...document,
        id: "invalid-id",
      }),
    /valid UUID/,
  );
});

test("rejects unsupported processing and indexing states", () => {
  for (const field of ["status", "indexing_status"]) {
    assert.throws(
      () =>
        decodeDocumentResponse({
          ...document,
          [field]: "unknown",
        }),
      /unsupported lifecycle status/,
    );
  }
});

test("preserves independent lifecycle states and zero chunks", () => {
  const pending = {
    ...document,
    status: "pending",
    indexing_status: "pending",
    chunk_count: 0,
  };

  assert.deepEqual(
    decodeDocumentResponse(pending),
    pending,
  );

  const failedIndexing = {
    ...document,
    status: "completed",
    indexing_status: "failed",
  };

  assert.deepEqual(
    decodeDocumentResponse(failedIndexing),
    failedIndexing,
  );
});

test("rejects invalid document sizes and chunk counts", () => {
  for (const invalid of [
    { file_size_bytes: 0 },
    { file_size_bytes: -1 },
    { chunk_count: -1 },
    { chunk_count: 1.5 },
    { chunk_count: "3" },
  ]) {
    assert.throws(
      () =>
        decodeDocumentResponse({
          ...document,
          ...invalid,
        }),
      /must be an integer/,
    );
  }
});

test("rejects invalid timestamps and missing required fields", () => {
  assert.throws(
    () =>
      decodeDocumentResponse({
        ...document,
        created_at: "invalid-date",
      }),
    /valid datetime/,
  );

  const incomplete = { ...document };

  delete incomplete.chunk_count;

  assert.throws(
    () => decodeDocumentResponse(incomplete),
    /chunk_count/,
  );
});

test("decodes a populated document list", () => {
  const payload = {
    items: [document],
    total: 14,
    limit: 5,
    offset: 0,
  };

  assert.deepEqual(
    decodeDocumentListResponse(payload),
    payload,
  );
});

test("accepts an empty page beyond the final offset", () => {
  const payload = {
    items: [],
    total: 14,
    limit: 5,
    offset: 20,
  };

  assert.deepEqual(
    decodeDocumentListResponse(payload),
    payload,
  );
});

test("rejects invalid document list metadata and items", () => {
  const payload = {
    items: [document],
    total: 14,
    limit: 5,
    offset: 0,
  };

  for (const invalid of [
    { items: null },
    { items: [{}] },
    { total: -1 },
    { limit: 0 },
    { limit: 101 },
    { offset: -1 },
  ]) {
    assert.throws(() =>
      decodeDocumentListResponse({
        ...payload,
        ...invalid,
      }),
    );
  }
});

test("decodes complete document detail metadata", () => {
  assert.deepEqual(
    decodeDocumentDetailResponse(detail),
    detail,
  );
});

test("accepts nullable extraction metadata", () => {
  const nullableDetail = {
    ...detail,
    page_count: null,
    extracted_char_count: null,
  };

  assert.deepEqual(
    decodeDocumentDetailResponse(nullableDetail),
    nullableDetail,
  );
});

test("rejects invalid or missing detail metadata", () => {
  assert.throws(
    () =>
      decodeDocumentDetailResponse({
        ...detail,
        page_count: -1,
      }),
    /page_count/,
  );

  assert.throws(
    () =>
      decodeDocumentDetailResponse({
        ...detail,
        updated_at: "invalid-date",
      }),
    /valid datetime/,
  );

  const incomplete = { ...detail };

  delete incomplete.extracted_char_count;

  assert.throws(
    () => decodeDocumentDetailResponse(incomplete),
    /extracted_char_count/,
  );
});
