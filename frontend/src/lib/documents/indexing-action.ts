import type { DocumentResponse } from "../api/contracts/documents.ts";

export type DocumentIndexingAction = "index" | "retry" | null;

type IndexingMetadata = Pick<
  DocumentResponse,
  "status" | "indexing_status" | "chunk_count"
>;

/**
 * Determine whether a processed document can be indexed or retried.
 */
export function getDocumentIndexingAction(
  document: IndexingMetadata,
): DocumentIndexingAction {
  if (
    document.status !== "completed" ||
    document.chunk_count <= 0
  ) {
    return null;
  }

  switch (document.indexing_status) {
    case "pending":
      return "index";

    case "failed":
      return "retry";

    default:
      return null;
  }
}
