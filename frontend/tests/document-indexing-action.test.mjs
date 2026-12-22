import assert from "node:assert/strict";
import test from "node:test";

import {
  getDocumentIndexingAction,
} from "../src/lib/documents/indexing-action.ts";

function document(
  status = "completed",
  indexingStatus = "pending",
  chunkCount = 1,
) {
  return {
    status,
    indexing_status: indexingStatus,
    chunk_count: chunkCount,
  };
}

test("allows indexing for processed documents with pending indexing", () => {
  assert.equal(
    getDocumentIndexingAction(document()),
    "index",
  );
});

test("allows retrying failed indexing", () => {
  assert.equal(
    getDocumentIndexingAction(
      document("completed", "failed"),
    ),
    "retry",
  );
});

test("prevents indexing already indexed or actively indexing documents", () => {
  for (const status of ["completed", "processing"]) {
    assert.equal(
      getDocumentIndexingAction(
        document("completed", status),
      ),
      null,
    );
  }
});

test("prevents indexing documents that have not completed processing", () => {
  const indexingStates = [
    "pending",
    "processing",
    "completed",
    "failed",
  ];

  for (const processingStatus of [
    "pending",
    "processing",
    "failed",
  ]) {
    for (const indexingStatus of indexingStates) {
      assert.equal(
        getDocumentIndexingAction(
          document(processingStatus, indexingStatus),
        ),
        null,
      );
    }
  }
});

test("prevents indexing documents without extracted chunks", () => {
  for (const status of ["pending", "failed"]) {
    assert.equal(
      getDocumentIndexingAction(
        document("completed", status, 0),
      ),
      null,
    );
  }
});
