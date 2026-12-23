import assert from "node:assert/strict";
import test from "node:test";

import {
  buildScopedQuestionRequest,
  isScopeEligible,
  isValidQuestionScope,
  removeScopeDocument,
  ScopeEligibilityError,
  toggleScopeDocument,
  verifyQuestionScope,
} from "../src/lib/assistant/question-scope.ts";

const FIRST_ID = "28ffd589-2c16-4a0c-b4da-bcabdf7e2090";
const SECOND_ID = "55a24206-15fc-4281-9e49-6e617b1ccdd6";

const first = {
  id: FIRST_ID,
  filename: "credit_policy.txt",
  content_type: "text/plain",
  file_size_bytes: 500,
  status: "completed",
  indexing_status: "completed",
  chunk_count: 3,
  created_at: "2026-12-22T12:00:00Z",
};

const second = {
  ...first,
  id: SECOND_ID,
  filename: "compliance_policy.txt",
};

const all = { kind: "all" };

function selection(...documents) {
  return {
    kind: "selected",
    documents: documents.map(({ id, filename }) => ({
      id,
      filename,
    })),
  };
}

function detailResponse(document) {
  return new Response(
    JSON.stringify({
      ...document,
      updated_at: "2026-12-22T12:00:00Z",
      page_count: 1,
      extracted_char_count: 480,
    }),
    {
      headers: {
        "Content-Type": "application/json",
      },
    },
  );
}

test("allows completed and indexed documents containing chunks", () => {
  assert.equal(isScopeEligible(first), true);
});

test("rejects documents with incomplete processing", () => {
  for (const status of ["pending", "processing", "failed"]) {
    assert.equal(
      isScopeEligible({ ...first, status }),
      false,
    );
  }
});

test("rejects documents with incomplete indexing", () => {
  for (const indexing_status of ["pending", "processing", "failed"]) {
    assert.equal(
      isScopeEligible({ ...first, indexing_status }),
      false,
    );
  }
});

test("rejects documents without extracted chunks", () => {
  assert.equal(
    isScopeEligible({ ...first, chunk_count: 0 }),
    false,
  );
});

test("adds selected documents and normalizes identifiers", () => {
  assert.deepEqual(
    toggleScopeDocument([], {
      ...first,
      id: FIRST_ID.toUpperCase(),
    }),
    [{ id: FIRST_ID, filename: first.filename }],
  );
});

test("toggles an existing selection regardless of UUID casing", () => {
  assert.deepEqual(
    toggleScopeDocument(selection(first).documents, {
      ...first,
      id: FIRST_ID.toUpperCase(),
    }),
    [],
  );
});

test("prevents selecting ineligible documents", () => {
  assert.deepEqual(
    toggleScopeDocument([], {
      ...first,
      indexing_status: "failed",
    }),
    [],
  );
});

test("preserves selections from other pages without mutation", () => {
  const before = selection(first).documents;

  const after = toggleScopeDocument(before, second);

  assert.equal(before.length, 1);
  assert.equal(after.length, 2);

  assert.deepEqual(
    removeScopeDocument(after, FIRST_ID),
    selection(second).documents,
  );
});

test("builds unrestricted question requests", () => {
  assert.deepEqual(
    buildScopedQuestionRequest("Question", all),
    { question: "Question" },
  );
});

test("builds single-document question requests", () => {
  assert.deepEqual(
    buildScopedQuestionRequest("Question", selection(first)),
    {
      question: "Question",
      document_id: FIRST_ID,
    },
  );
});

test("builds multiple-document question requests", () => {
  assert.deepEqual(
    buildScopedQuestionRequest(
      "Question",
      selection(first, second),
    ),
    {
      question: "Question",
      document_ids: [FIRST_ID, SECOND_ID],
    },
  );
});

test("never converts an empty selected scope into all documents", () => {
  const scope = selection();

  assert.equal(isValidQuestionScope(scope), false);

  assert.throws(
    () => buildScopedQuestionRequest("Question", scope),
    ScopeEligibilityError,
  );
});

test("rejects duplicate and malformed selected identifiers", () => {
  const duplicate = selection(first, {
    ...first,
    id: FIRST_ID.toUpperCase(),
  });

  const malformed = selection({
    ...first,
    id: "invalid-id",
  });

  assert.equal(isValidQuestionScope(duplicate), false);
  assert.equal(isValidQuestionScope(malformed), false);
});

test("does not make document detail calls for unrestricted scope", async (t) => {
  let calls = 0;

  t.mock.method(globalThis, "fetch", async () => {
    calls += 1;
    return detailResponse(first);
  });

  await verifyQuestionScope(all);

  assert.equal(calls, 0);
});

test("revalidates selected documents through the detail API", async (t) => {
  const calls = [];

  t.mock.method(globalThis, "fetch", async (url) => {
    calls.push(String(url));

    return detailResponse(
      String(url).endsWith(FIRST_ID)
        ? first
        : second,
    );
  });

  await verifyQuestionScope(selection(first, second));

  assert.deepEqual(calls.sort(), [
    `/api/kip/documents/${FIRST_ID}`,
    `/api/kip/documents/${SECOND_ID}`,
  ].sort());
});

test("rejects a selection that is no longer indexed", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    detailResponse({
      ...first,
      indexing_status: "failed",
    }),
  );

  await assert.rejects(
    verifyQuestionScope(selection(first)),
    ScopeEligibilityError,
  );
});

test("preserves cancellation during scope verification", async (t) => {
  const controller = new AbortController();

  let calls = 0;

  t.mock.method(globalThis, "fetch", async () => {
    calls += 1;
    return detailResponse(first);
  });

  controller.abort();

  await assert.rejects(
    verifyQuestionScope(
      selection(first),
      controller.signal,
    ),
    (error) => error.name === "AbortError",
  );

  assert.equal(calls, 0);
});
