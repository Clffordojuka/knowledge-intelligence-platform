import { requestJson } from "./client.ts";

import type {
  DocumentDetailResponse,
  DocumentListParams,
  DocumentListResponse,
  DocumentResponse,
} from "./contracts/documents";

import {
  decodeDocumentDetailResponse,
  decodeDocumentListResponse,
  decodeDocumentResponse,
  isDocumentId,
} from "./decoders/documents.ts";

export const DEFAULT_DOCUMENT_PAGE_SIZE = 25;

function requireDocumentId(documentId: string): void {
  if (!isDocumentId(documentId)) {
    throw new TypeError(
      "A valid document identifier is required.",
    );
  }
}

/**
 * Retrieve a paginated collection of knowledge sources.
 */
export async function listDocuments(
  params: DocumentListParams = {},
  signal?: AbortSignal,
): Promise<DocumentListResponse> {
  const {
    limit = DEFAULT_DOCUMENT_PAGE_SIZE,
    offset = 0,
  } = params;

  if (
    !Number.isSafeInteger(limit) ||
    limit < 1 ||
    limit > 100
  ) {
    throw new RangeError(
      "Document page size must be between 1 and 100.",
    );
  }

  if (
    !Number.isSafeInteger(offset) ||
    offset < 0
  ) {
    throw new RangeError(
      "Document offset must be a non-negative integer.",
    );
  }

  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });

  return requestJson(`/documents?${query.toString()}`, {
    method: "GET",
    signal,
    decode: decodeDocumentListResponse,
  });
}

/**
 * Retrieve detailed metadata for a single knowledge source.
 */
export async function getDocument(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentDetailResponse> {
  requireDocumentId(documentId);

  return requestJson(
    `/documents/${encodeURIComponent(documentId)}`,
    {
      method: "GET",
      signal,
      decode: (payload) => {
        const document = decodeDocumentDetailResponse(payload);

        if (
          document.id.toLowerCase() !==
          documentId.toLowerCase()
        ) {
          throw new TypeError(
            "The returned document does not match the requested identifier.",
          );
        }

        return document;
      },
    },
  );
}

/**
 * Upload a knowledge source for processing and vector indexing.
 */
export async function uploadDocument(
  file: File,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  const formData = new FormData();

  formData.append("file", file, file.name);

  return requestJson("/documents", {
    method: "POST",
    body: formData,
    signal,
    decode: decodeDocumentResponse,
  });
}

/**
 * Retry vector indexing for an existing document.
 */
export async function retryDocumentIndexing(
  documentId: string,
  signal?: AbortSignal,
): Promise<DocumentResponse> {
  requireDocumentId(documentId);

  return requestJson(
    `/documents/${encodeURIComponent(documentId)}/index`,
    {
      method: "POST",
      signal,
      decode: (payload) => {
        const document = decodeDocumentResponse(payload);

        if (
          document.id.toLowerCase() !==
          documentId.toLowerCase()
        ) {
          throw new TypeError(
            "The returned document does not match the requested identifier.",
          );
        }

        return document;
      },
    },
  );
}
