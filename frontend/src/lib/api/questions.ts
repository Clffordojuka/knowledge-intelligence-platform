import { requestJson } from "./client.ts";

import {
  MAX_QUESTION_LENGTH,
} from "./contracts/questions.ts";

import type {
  QuestionRequest,
  QuestionAnswerResponse,
} from "./contracts/questions";

import { isDocumentId } from "./decoders/documents.ts";

import {
  decodeQuestionAnswerResponse,
} from "./decoders/questions.ts";

function normalizeDocumentId(value: unknown): string {
  if (
    typeof value !== "string" ||
    !isDocumentId(value)
  ) {
    throw new TypeError(
      "A valid document identifier is required.",
    );
  }

  return value.toLowerCase();
}

export function normalizeQuestionRequest(
  request: QuestionRequest,
): QuestionRequest {
  if (typeof request.question !== "string") {
    throw new TypeError("A question is required.");
  }

  const question = request.question.trim();

  if (!question) {
    throw new TypeError("The question cannot be blank.");
  }

  if (Array.from(question).length > MAX_QUESTION_LENGTH) {
    throw new RangeError(
      `The question cannot exceed ${MAX_QUESTION_LENGTH} characters.`,
    );
  }

  const documentId = request.document_id;
  const documentIds = request.document_ids;

  if (documentId != null && documentIds != null) {
    throw new TypeError(
      "Provide document_id or document_ids, not both.",
    );
  }

  if (documentId != null) {
    return {
      question,
      document_id: normalizeDocumentId(documentId),
    };
  }

  if (documentIds != null) {
    if (
      !Array.isArray(documentIds) ||
      documentIds.length === 0
    ) {
      throw new TypeError(
        "Document selection cannot be empty.",
      );
    }

    const normalizedIds = documentIds.map(
      normalizeDocumentId,
    );

    if (
      new Set(normalizedIds).size !== normalizedIds.length
    ) {
      throw new TypeError(
        "Document selection cannot contain duplicates.",
      );
    }

    return {
      question,
      document_ids: normalizedIds,
    };
  }

  return { question };
}

/**
 * Submit an independent evidence-grounded question.
 */
export async function askQuestion(
  input: QuestionRequest,
  signal?: AbortSignal,
): Promise<QuestionAnswerResponse> {
  const request = normalizeQuestionRequest(input);

  const scope =
    request.document_ids ??
    (request.document_id
      ? [request.document_id]
      : undefined);

  return requestJson("/questions/ask", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(request),
    signal,
    decode: (payload) => {
      const response = decodeQuestionAnswerResponse(payload);

      if (
        scope &&
        response.citations.some(
          (citation) =>
            !scope.includes(
              citation.document_id.toLowerCase(),
            ),
        )
      ) {
        throw new TypeError(
          "The response contains citations outside the requested document scope.",
        );
      }

      return response;
    },
  });
}
