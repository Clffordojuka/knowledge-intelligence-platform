import type {
  Citation,
  QuestionAnswerResponse,
} from "../contracts/questions";

import { isDocumentId } from "./documents.ts";

function requireObject(
  value: unknown,
): Record<string, unknown> {
  if (
    typeof value !== "object" ||
    value === null ||
    Array.isArray(value)
  ) {
    throw new TypeError("Expected an object.");
  }

  return value as Record<string, unknown>;
}

function requireString(
  value: unknown,
  field: string,
): string {
  if (typeof value !== "string") {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

function requireNonBlankString(
  value: unknown,
  field: string,
): string {
  const result = requireString(value, field);

  if (!result.trim()) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return result;
}

function requireUuid(
  value: unknown,
  field: string,
): string {
  if (
    typeof value !== "string" ||
    !isDocumentId(value)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

function nullableString(
  value: unknown,
  field: string,
): string | null {
  if (value === undefined || value === null) {
    return null;
  }

  return requireString(value, field);
}

function nullableInteger(
  value: unknown,
  field: string,
): number | null {
  if (value === undefined || value === null) {
    return null;
  }

  if (
    typeof value !== "number" ||
    !Number.isSafeInteger(value)
  ) {
    throw new TypeError(`Invalid ${field}.`);
  }

  return value;
}

export function decodeCitation(
  payload: unknown,
): Citation {
  const value = requireObject(payload);

  if (!Array.isArray(value.chunk_ids)) {
    throw new TypeError("Invalid citation chunk IDs.");
  }

  const evidence = requireString(
    value.evidence,
    "citation evidence",
  );

  if (evidence.length === 0) {
    throw new TypeError("Citation evidence cannot be empty.");
  }

  return {
    citation_id: requireNonBlankString(
      value.citation_id,
      "citation identifier",
    ),
    document_id: requireUuid(
      value.document_id,
      "citation document identifier",
    ),
    filename: requireString(
      value.filename,
      "citation filename",
    ),
    section_title: nullableString(
      value.section_title,
      "citation section title",
    ),
    page_start: nullableInteger(
      value.page_start,
      "citation start page",
    ),
    page_end: nullableInteger(
      value.page_end,
      "citation end page",
    ),
    chunk_ids: value.chunk_ids.map((id) =>
      requireUuid(id, "citation chunk identifier"),
    ),
    evidence,
  };
}

export function decodeQuestionAnswerResponse(
  payload: unknown,
): QuestionAnswerResponse {
  const value = requireObject(payload);

  const question = requireNonBlankString(
    value.question,
    "question",
  );

  const answer = requireNonBlankString(
    value.answer,
    "answer",
  );

  const status = value.status;

  if (
    status !== "answered" &&
    status !== "insufficient_evidence"
  ) {
    throw new TypeError("Invalid answer status.");
  }

  const rawCitations =
    value.citations === undefined
      ? []
      : value.citations;

  if (!Array.isArray(rawCitations)) {
    throw new TypeError("Invalid answer citations.");
  }

  const citations = rawCitations.map(decodeCitation);

  if (status === "answered" && citations.length === 0) {
    throw new TypeError(
      "An answered response must contain citations.",
    );
  }

  if (
    status === "insufficient_evidence" &&
    citations.length > 0
  ) {
    throw new TypeError(
      "An insufficient-evidence response cannot contain citations.",
    );
  }

  const citationIds = citations.map(
    (citation) => citation.citation_id,
  );

  if (new Set(citationIds).size !== citationIds.length) {
    throw new TypeError(
      "Response citation IDs must be unique.",
    );
  }

  return {
    question,
    answer,
    status,
    citations,
  };
}
