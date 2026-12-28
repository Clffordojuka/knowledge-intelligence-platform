"use client";

import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import type {
  DocumentListParams,
} from "@/lib/api/contracts/documents";

import {
  documentDetailQueryOptions,
  documentListQueryOptions,
  retryIndexingMutationOptions,
  uploadDocumentMutationOptions,
} from "@/lib/queries/documents";

/**
 * Fetch the paginated knowledge-source collection.
 */
export function useDocumentList(
  params: DocumentListParams = {},
  enabled = true,
) {
  return useQuery({
    ...documentListQueryOptions(params),
    enabled,
  });
}

/**
 * Fetch details for the selected document.
 */
export function useDocumentDetail(
  documentId: string | null,
) {
  return useQuery(
    documentDetailQueryOptions(documentId),
  );
}

/**
 * Upload a new knowledge source.
 */
export function useUploadDocument() {
  const queryClient = useQueryClient();

  return useMutation(
    uploadDocumentMutationOptions(queryClient),
  );
}

/**
 * Retry vector indexing for an existing knowledge source.
 */
export function useRetryDocumentIndexing() {
  const queryClient = useQueryClient();

  return useMutation(
    retryIndexingMutationOptions(queryClient),
  );
}
