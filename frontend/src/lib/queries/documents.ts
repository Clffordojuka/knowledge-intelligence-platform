import {
  keepPreviousData,
  mutationOptions,
  queryOptions,
  skipToken,
  type QueryClient,
} from "@tanstack/react-query";

import { ApiError } from "../api/client.ts";

import type {
  DocumentListParams,
} from "../api/contracts/documents";

import {
  DEFAULT_DOCUMENT_PAGE_SIZE,
  getDocument,
  listDocuments,
  retryDocumentIndexing,
  uploadDocument,
} from "../api/documents.ts";

function normalizeListParams(
  params: DocumentListParams = {},
): Required<DocumentListParams> {
  return {
    limit: params.limit ?? DEFAULT_DOCUMENT_PAGE_SIZE,
    offset: params.offset ?? 0,
  };
}

/**
 * Centralized document cache key definitions.
 */
export const documentKeys = {
  all: ["documents"] as const,

  lists: () =>
    [...documentKeys.all, "list"] as const,

  list: (params: DocumentListParams = {}) =>
    [
      ...documentKeys.lists(),
      normalizeListParams(params),
    ] as const,

  details: () =>
    [...documentKeys.all, "detail"] as const,

  detail: (documentId: string | null) =>
    [
      ...documentKeys.details(),
      documentId?.toLowerCase() ?? null,
    ] as const,
};

/**
 * Retry only potentially transient query failures.
 */
export function shouldRetryDocumentQuery(
  failureCount: number,
  error: unknown,
): boolean {
  if (failureCount >= 1 || !(error instanceof ApiError)) {
    return false;
  }

  if (error.kind === "network") {
    return true;
  }

  return (
    error.kind === "http" &&
    error.status !== undefined &&
    [500, 502, 503, 504].includes(error.status)
  );
}

/**
 * Paginated document listing query.
 */
export function documentListQueryOptions(
  params: DocumentListParams = {},
) {
  const normalized = normalizeListParams(params);

  return queryOptions({
    queryKey: documentKeys.list(normalized),

    queryFn: ({ signal }) =>
      listDocuments(normalized, signal),

    staleTime: 30_000,

    placeholderData: keepPreviousData,

    retry: shouldRetryDocumentQuery,
  });
}

/**
 * Document detail query, disabled when no document is selected.
 */
export function documentDetailQueryOptions(
  documentId: string | null,
) {
  return queryOptions({
    queryKey: documentKeys.detail(documentId),

    queryFn:
      documentId === null
        ? skipToken
        : ({ signal }) =>
            getDocument(documentId, signal),

    staleTime: 30_000,

    retry: shouldRetryDocumentQuery,
  });
}

/**
 * Refresh affected document queries after a mutation.
 */
export async function invalidateDocumentQueries(
  queryClient: QueryClient,
  documentId?: string,
): Promise<void> {
  const invalidations = [
    queryClient.invalidateQueries({
      queryKey: documentKeys.lists(),
    }),
  ];

  if (documentId) {
    invalidations.push(
      queryClient.invalidateQueries({
        queryKey: documentKeys.detail(documentId),
      }),
    );
  }

  await Promise.all(invalidations);
}

/**
 * Upload mutation with explicit cache invalidation.
 */
export function uploadDocumentMutationOptions(
  queryClient: QueryClient,
) {
  return mutationOptions({
    mutationKey: [...documentKeys.all, "upload"],

    mutationFn: (file: File) =>
      uploadDocument(file),

    retry: false,

    onSettled: async (document) => {
      await invalidateDocumentQueries(
        queryClient,
        document?.id,
      );
    },
  });
}

/**
 * Retry indexing mutation for an existing document.
 */
export function retryIndexingMutationOptions(
  queryClient: QueryClient,
) {
  return mutationOptions({
    mutationKey: [...documentKeys.all, "retry-indexing"],

    mutationFn: (documentId: string) =>
      retryDocumentIndexing(documentId),

    retry: false,

    onSettled: async (_document, _error, documentId) => {
      await invalidateDocumentQueries(
        queryClient,
        documentId,
      );
    },
  });
}
