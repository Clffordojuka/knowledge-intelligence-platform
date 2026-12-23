import type {
  DocumentResponse,
} from "../api/contracts/documents";

import type {
  QuestionRequest,
} from "../api/contracts/questions";

import { getDocument } from "../api/documents.ts";
import { isDocumentId } from "../api/decoders/documents.ts";

export type ScopeDocument = Pick<
  DocumentResponse,
  "id" | "filename"
>;

export type QuestionScope =
  | { kind: "all" }
  | {
      kind: "selected";
      documents: readonly ScopeDocument[];
    };

export class ScopeEligibilityError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ScopeEligibilityError";
  }
}

export function isScopeEligible(
  document: DocumentResponse,
): boolean {
  return (
    document.status === "completed" &&
    document.indexing_status === "completed" &&
    document.chunk_count > 0
  );
}

export function removeScopeDocument(
  documents: readonly ScopeDocument[],
  documentId: string,
): ScopeDocument[] {
  const normalizedId = documentId.toLowerCase();

  return documents.filter(
    (document) =>
      document.id.toLowerCase() !== normalizedId,
  );
}

export function toggleScopeDocument(
  documents: readonly ScopeDocument[],
  document: DocumentResponse,
): ScopeDocument[] {
  const id = document.id.toLowerCase();

  if (
    documents.some(
      (selected) => selected.id.toLowerCase() === id,
    )
  ) {
    return removeScopeDocument(documents, id);
  }

  if (!isDocumentId(id) || !isScopeEligible(document)) {
    return [...documents];
  }

  return [
    ...documents,
    {
      id,
      filename: document.filename,
    },
  ];
}

export function isValidQuestionScope(
  scope: QuestionScope,
): boolean {
  if (scope.kind === "all") {
    return true;
  }

  const ids = scope.documents.map(
    (document) => document.id.toLowerCase(),
  );

  return (
    ids.length > 0 &&
    ids.every(isDocumentId) &&
    new Set(ids).size === ids.length
  );
}

export function getQuestionScopeLabel(
  scope: QuestionScope,
): string {
  if (scope.kind === "all") {
    return "All knowledge sources";
  }

  const count = scope.documents.length;

  return `${count} ${count === 1 ? "document" : "documents"} selected`;
}

export function buildScopedQuestionRequest(
  question: string,
  scope: QuestionScope,
): QuestionRequest {
  if (!isValidQuestionScope(scope)) {
    throw new ScopeEligibilityError(
      "Select at least one valid document.",
    );
  }

  if (scope.kind === "all") {
    return { question };
  }

  const ids = scope.documents.map(
    (document) => document.id.toLowerCase(),
  );

  return ids.length === 1
    ? {
        question,
        document_id: ids[0],
      }
    : {
        question,
        document_ids: ids,
      };
}

/**
 * Revalidate selected documents using fresh API responses.
 * Never substitute an unrestricted scope for an invalid selection.
 */
export async function verifyQuestionScope(
  scope: QuestionScope,
  signal?: AbortSignal,
): Promise<void> {
  signal?.throwIfAborted();

  if (!isValidQuestionScope(scope)) {
    throw new ScopeEligibilityError(
      "The selected document scope is invalid.",
    );
  }

  if (scope.kind === "all") {
    return;
  }

  const batchSize = 4;

  for (
    let offset = 0;
    offset < scope.documents.length;
    offset += batchSize
  ) {
    signal?.throwIfAborted();

    const batch = scope.documents.slice(
      offset,
      offset + batchSize,
    );

    const documents = await Promise.all(
      batch.map((document) =>
        getDocument(document.id, signal),
      ),
    );

    signal?.throwIfAborted();

    if (!documents.every(isScopeEligible)) {
      throw new ScopeEligibilityError(
        "A selected document is no longer ready for retrieval. Review the knowledge scope and try again.",
      );
    }
  }
}
