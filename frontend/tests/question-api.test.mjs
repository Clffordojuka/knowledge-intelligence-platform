import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_QUESTION_LENGTH,
} from "../src/lib/api/contracts/questions.ts";

import {
  decodeCitation,
  decodeQuestionAnswerResponse,
} from "../src/lib/api/decoders/questions.ts";

import {
  askQuestion,
  normalizeQuestionRequest,
} from "../src/lib/api/questions.ts";

const DOCUMENT_ID = "28ffd589-2c16-4a0c-b4da-bcabdf7e2090";
const OTHER_DOCUMENT_ID = "55a24206-15fc-4281-9e49-6e617b1ccdd6";
const CHUNK_ID = "7f29a8d1-2b3c-4d5e-86f1-123456789abc";

const QUESTION = "What documents must a loan applicant provide?";

const citation = {
  citation_id: "S1",
  document_id: DOCUMENT_ID,
  filename: "credit_policy.txt",
  section_title: "Applicant requirements",
  page_start: 1,
  page_end: 2,
  chunk_ids: [CHUNK_ID],
  evidence: "Applicants must provide identification documents.",
};

const groundedAnswer = {
  question: QUESTION,
  answer: "Applicants must provide identification documents. [S1]",
  status: "answered",
  citations: [citation],
};

const insufficientAnswer = {
  question: QUESTION,
  answer: "The available evidence is insufficient.",
  status: "insufficient_evidence",
  citations: [],
};

function jsonResponse(
  payload,
  status = 200,
  correlationId = "question-test-001",
) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: {
      "Content-Type": "application/json",
      "X-Correlation-ID": correlationId,
    },
  });
}

// Request validation

test("normalizes an unrestricted question", () => {
  assert.deepEqual(
    normalizeQuestionRequest({
      question: `  ${QUESTION}  `,
    }),
    { question: QUESTION },
  );
});

test("normalizes a single-document scope", () => {
  assert.deepEqual(
    normalizeQuestionRequest({
      question: QUESTION,
      document_id: DOCUMENT_ID.toUpperCase(),
    }),
    {
      question: QUESTION,
      document_id: DOCUMENT_ID,
    },
  );
});

test("normalizes multiple document identifiers", () => {
  assert.deepEqual(
    normalizeQuestionRequest({
      question: QUESTION,
      document_ids: [
        DOCUMENT_ID.toUpperCase(),
        OTHER_DOCUMENT_ID,
      ],
    }),
    {
      question: QUESTION,
      document_ids: [DOCUMENT_ID, OTHER_DOCUMENT_ID],
    },
  );
});

test("accepts nullable document scopes", () => {
  assert.deepEqual(
    normalizeQuestionRequest({
      question: QUESTION,
      document_id: null,
      document_ids: null,
    }),
    { question: QUESTION },
  );
});

test("accepts questions exactly at the character limit", () => {
  const question = "a".repeat(MAX_QUESTION_LENGTH);

  assert.equal(
    normalizeQuestionRequest({ question }).question,
    question,
  );

  const unicodeQuestion =
    String.fromCodePoint(0x1f600).repeat(MAX_QUESTION_LENGTH);

  assert.equal(
    normalizeQuestionRequest({
      question: unicodeQuestion,
    }).question,
    unicodeQuestion,
  );
});

test("rejects blank and non-string questions", () => {
  for (const question of ["", "   ", null, 123, undefined]) {
    assert.throws(
      () => normalizeQuestionRequest({ question }),
      TypeError,
    );
  }
});

test("rejects questions exceeding the character limit", () => {
  assert.throws(
    () => normalizeQuestionRequest({
      question: "a".repeat(MAX_QUESTION_LENGTH + 1),
    }),
    RangeError,
  );
});

test("rejects invalid document identifiers", () => {
  assert.throws(
    () => normalizeQuestionRequest({
      question: QUESTION,
      document_id: "invalid-id",
    }),
    TypeError,
  );

  assert.throws(
    () => normalizeQuestionRequest({
      question: QUESTION,
      document_ids: [DOCUMENT_ID, "invalid-id"],
    }),
    TypeError,
  );
});

test("rejects simultaneous single and multiple document scopes", () => {
  assert.throws(
    () => normalizeQuestionRequest({
      question: QUESTION,
      document_id: DOCUMENT_ID,
      document_ids: [OTHER_DOCUMENT_ID],
    }),
    TypeError,
  );
});

test("rejects empty or malformed document selections", () => {
  for (const document_ids of [[], "invalid-selection"]) {
    assert.throws(
      () => normalizeQuestionRequest({
        question: QUESTION,
        document_ids,
      }),
      TypeError,
    );
  }
});

test("rejects duplicate document identifiers regardless of casing", () => {
  assert.throws(
    () => normalizeQuestionRequest({
      question: QUESTION,
      document_ids: [
        DOCUMENT_ID,
        DOCUMENT_ID.toUpperCase(),
      ],
    }),
    TypeError,
  );
});

// Response decoding

test("decodes a grounded answer and preserves evidence metadata", () => {
  const decoded = decodeQuestionAnswerResponse({
    ...groundedAnswer,
    internal_diagnostics: "not public",
    citations: [{
      ...citation,
      internal_score: 0.95,
    }],
  });

  assert.deepEqual(decoded, groundedAnswer);
});

test("accepts missing and nullable citation provenance", () => {
  const decoded = decodeCitation({
    citation_id: citation.citation_id,
    document_id: citation.document_id,
    filename: citation.filename,
    chunk_ids: citation.chunk_ids,
    evidence: citation.evidence,
    section_title: null,
  });

  assert.equal(decoded.section_title, null);
  assert.equal(decoded.page_start, null);
  assert.equal(decoded.page_end, null);
});

test("decodes insufficient-evidence responses", () => {
  assert.deepEqual(
    decodeQuestionAnswerResponse(insufficientAnswer),
    insufficientAnswer,
  );
});

test("accepts omitted citations for insufficient evidence", () => {
  assert.deepEqual(
    decodeQuestionAnswerResponse({
      question: QUESTION,
      answer: insufficientAnswer.answer,
      status: "insufficient_evidence",
    }),
    insufficientAnswer,
  );
});

test("rejects unsupported answer states", () => {
  assert.throws(
    () => decodeQuestionAnswerResponse({
      ...groundedAnswer,
      status: "unknown",
    }),
    TypeError,
  );
});

test("rejects blank questions and answers in responses", () => {
  for (const field of ["question", "answer"]) {
    assert.throws(
      () => decodeQuestionAnswerResponse({
        ...groundedAnswer,
        [field]: "   ",
      }),
      TypeError,
    );
  }
});

test("rejects answered responses without citations", () => {
  assert.throws(
    () => decodeQuestionAnswerResponse({
      ...groundedAnswer,
      citations: [],
    }),
    TypeError,
  );
});

test("rejects insufficient-evidence responses containing citations", () => {
  assert.throws(
    () => decodeQuestionAnswerResponse({
      ...insufficientAnswer,
      citations: [citation],
    }),
    TypeError,
  );
});

test("rejects duplicate citation identifiers", () => {
  assert.throws(
    () => decodeQuestionAnswerResponse({
      ...groundedAnswer,
      citations: [citation, { ...citation }],
    }),
    TypeError,
  );
});

test("rejects malformed citation metadata", () => {
  const invalidFields = [
    { citation_id: "" },
    { document_id: "invalid-uuid" },
    { filename: 123 },
    { section_title: 123 },
    { page_start: 1.5 },
    { page_end: "2" },
    { chunk_ids: "invalid" },
    { chunk_ids: ["invalid-uuid"] },
    { evidence: "" },
    { evidence: null },
  ];

  for (const fields of invalidFields) {
    assert.throws(
      () => decodeCitation({
        ...citation,
        ...fields,
      }),
      TypeError,
    );
  }
});

test("rejects malformed citation collections", () => {
  for (const citations of [null, {}, "invalid", [null]]) {
    assert.throws(
      () => decodeQuestionAnswerResponse({
        ...groundedAnswer,
        citations,
      }),
      TypeError,
    );
  }
});

// API transport

test("submits unrestricted questions as JSON through the gateway", async (t) => {
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(String(url), "/api/kip/questions/ask");
    assert.equal(init.method, "POST");

    const headers = new Headers(init.headers);

    assert.equal(
      headers.get("Content-Type"),
      "application/json",
    );

    assert.deepEqual(
      JSON.parse(init.body),
      { question: QUESTION },
    );

    return jsonResponse(groundedAnswer);
  });

  const result = await askQuestion({
    question: `  ${QUESTION}  `,
  });

  assert.deepEqual(result, groundedAnswer);
});

test("forwards single-document scope and cancellation signals", async (t) => {
  const controller = new AbortController();

  t.mock.method(globalThis, "fetch", async (_url, init) => {
    assert.equal(init.signal, controller.signal);

    assert.deepEqual(
      JSON.parse(init.body),
      {
        question: QUESTION,
        document_id: DOCUMENT_ID,
      },
    );

    return jsonResponse(groundedAnswer);
  });

  const result = await askQuestion(
    {
      question: QUESTION,
      document_id: DOCUMENT_ID,
    },
    controller.signal,
  );

  assert.deepEqual(result, groundedAnswer);
});

test("forwards multiple-document scopes", async (t) => {
  t.mock.method(globalThis, "fetch", async (_url, init) => {
    assert.deepEqual(
      JSON.parse(init.body),
      {
        question: QUESTION,
        document_ids: [
          DOCUMENT_ID,
          OTHER_DOCUMENT_ID,
        ],
      },
    );

    return jsonResponse(groundedAnswer);
  });

  const result = await askQuestion({
    question: QUESTION,
    document_ids: [
      DOCUMENT_ID,
      OTHER_DOCUMENT_ID,
    ],
  });

  assert.deepEqual(result, groundedAnswer);
});

test("rejects invalid requests without making HTTP calls", async (t) => {
  let calls = 0;

  t.mock.method(globalThis, "fetch", async () => {
    calls += 1;
    return jsonResponse(groundedAnswer);
  });

  await assert.rejects(
    askQuestion({ question: "   " }),
    TypeError,
  );

  assert.equal(calls, 0);
});

test("rejects citations outside the requested document scope", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse(groundedAnswer),
  );

  await assert.rejects(
    askQuestion({
      question: QUESTION,
      document_id: OTHER_DOCUMENT_ID,
    }),
    (error) => error.kind === "invalid_response",
  );
});

test("classifies malformed successful answers as invalid responses", async (t) => {
  t.mock.method(globalThis, "fetch", async () =>
    jsonResponse({
      ...groundedAnswer,
      citations: [],
    }),
  );

  await assert.rejects(
    askQuestion({ question: QUESTION }),
    (error) => error.kind === "invalid_response",
  );
});

test("preserves HTTP failures and correlation IDs without retrying", async (t) => {
  let responseStatus = 422;
  let calls = 0;

  t.mock.method(globalThis, "fetch", async () => {
    calls += 1;

    return jsonResponse(
      { detail: "Question answering failed." },
      responseStatus,
    );
  });

  for (const status of [422, 502, 503]) {
    responseStatus = status;

    await assert.rejects(
      askQuestion({ question: QUESTION }),
      (error) =>
        error.kind === "http" &&
        error.status === status &&
        error.correlationId === "question-test-001",
    );
  }

  assert.equal(calls, 3);
});

test("classifies network failures without automatically retrying", async (t) => {
  let calls = 0;

  t.mock.method(globalThis, "fetch", async () => {
    calls += 1;
    throw new TypeError("Failed to fetch");
  });

  await assert.rejects(
    askQuestion({ question: QUESTION }),
    (error) => error.kind === "network",
  );

  assert.equal(calls, 1);
});

test("preserves question request cancellation", async (t) => {
  const cancellation = new DOMException(
    "The operation was aborted.",
    "AbortError",
  );

  t.mock.method(globalThis, "fetch", async () => {
    throw cancellation;
  });

  await assert.rejects(
    askQuestion({ question: QUESTION }),
    (error) => error.name === "AbortError",
  );
});
