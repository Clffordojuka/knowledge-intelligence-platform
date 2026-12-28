"use client";

import { useRef, useState } from "react";
import {
  AlertCircle,
  FileText,
  RefreshCw,
  UploadCloud,
} from "lucide-react";

import { DocumentDetailSheet } from "@/components/documents/document-detail-sheet";
import { DocumentList } from "@/components/documents/document-list";
import { DocumentPagination } from "@/components/documents/document-pagination";
import { DocumentUploadSheet } from "@/components/documents/document-upload-sheet";
import { PageContent } from "@/components/page-content";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { useDocumentList } from "@/hooks/use-documents";
import { useWorkspacePreferences } from "@/hooks/use-workspace-preferences";
import { ApiError } from "@/lib/api/client";

function DocumentListLoading() {
  return (
    <div
      role="status"
      className="space-y-4 border-t p-5"
    >
      <span className="sr-only">
        Loading knowledge sources.
      </span>

      {Array.from({ length: 4 }, (_, index) => (
        <div
          key={index}
          aria-hidden="true"
          className="flex items-center gap-4 py-2"
        >
          <div className="size-10 shrink-0 animate-pulse rounded-lg bg-muted motion-reduce:animate-none" />

          <div className="flex-1 space-y-2">
            <div className="h-3 w-3/4 animate-pulse rounded bg-muted motion-reduce:animate-none" />
            <div className="h-3 w-1/3 animate-pulse rounded bg-muted motion-reduce:animate-none" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function DocumentsWorkspace() {
  const { preferences, persistence } =
    useWorkspacePreferences();

  const pageSize = preferences.documentPageSize;
  const preferencesReady = persistence !== "pending";

  const [pagination, setPagination] = useState({
    pageSize,
    offset: 0,
  });

  // Reset pagination when the preference changes without
  // remounting the workspace or closing active dialogs.
  if (pagination.pageSize !== pageSize) {
    setPagination({
      pageSize,
      offset: 0,
    });
  }

  const offset =
    pagination.pageSize === pageSize
      ? pagination.offset
      : 0;

  function setOffset(nextOffset: number) {
    setPagination((current) => ({
      ...current,
      offset: nextOffset,
    }));
  }

  const [uploadOpen, setUploadOpen] = useState(false);

  const uploadTriggerRef =
    useRef<HTMLButtonElement | null>(null);

  const [selectedDocumentId, setSelectedDocumentId] =
    useState<string | null>(null);

  const documentTriggerRef =
    useRef<HTMLButtonElement | null>(null);

  const documentsQuery = useDocumentList(
    {
      limit: pageSize,
      offset,
    },
    preferencesReady,
  );

  const page = preferencesReady
    ? documentsQuery.data
    : undefined;

  const correlationId =
    documentsQuery.error instanceof ApiError
      ? documentsQuery.error.correlationId
      : undefined;

  const isTransitioning =
    !preferencesReady ||
    documentsQuery.isFetching ||
    documentsQuery.isPlaceholderData;

  return (
    <>
      <PageHeader
        title="Knowledge Sources"
        description="Manage the documents used by your knowledge base."
        actions={
          <>
            <Button
              type="button"
              variant="outline"
              disabled={!preferencesReady || documentsQuery.isFetching}
              onClick={() => void documentsQuery.refetch()}
            >
              <RefreshCw
                aria-hidden="true"
                className={
                  documentsQuery.isFetching
                    ? "size-4 animate-spin motion-reduce:animate-none"
                    : "size-4"
                }
              />
              Refresh
            </Button>

            <Button
              ref={uploadTriggerRef}
              type="button"
              aria-haspopup="dialog"
              onClick={() => setUploadOpen(true)}
            >
              <UploadCloud aria-hidden="true" />
              Upload document
            </Button>
          </>
        }
      />

      <PageContent className="min-w-0 flex-1">
        <section
          aria-labelledby="document-library-heading"
          aria-busy={!preferencesReady || documentsQuery.isFetching}
          className="min-w-0 rounded-xl border bg-card text-card-foreground shadow-sm"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
            <div className="space-y-1">
              <h2
                id="document-library-heading"
                className="font-semibold tracking-tight"
              >
                Document library
              </h2>

              <p className="text-sm text-muted-foreground" aria-live="polite">
                {page
                  ? `${page.total} ${page.total === 1 ? "document" : "documents"}`
                  : "Knowledge base documents"}
              </p>
            </div>

            {preferencesReady && documentsQuery.isPlaceholderData ? (
              <p role="status" className="text-xs text-muted-foreground">
                Loading page {Math.floor(offset / pageSize) + 1}...
              </p>
            ) : documentsQuery.isFetching && page ? (
              <p role="status" className="text-xs text-muted-foreground">
                Refreshing...
              </p>
            ) : null}
          </div>

          {preferencesReady && documentsQuery.isError && (
            <div
              role="alert"
              className="flex flex-col gap-3 border-t border-destructive/20 bg-destructive/5 p-4 sm:p-5"
            >
              <div className="flex items-start gap-3">
                <AlertCircle
                  aria-hidden="true"
                  className="mt-0.5 size-5 shrink-0 text-destructive"
                />

                <div className="min-w-0 space-y-1">
                  <h3 className="text-sm font-medium text-destructive">
                    Unable to load documents
                  </h3>

                  <p className="text-sm text-muted-foreground">
                    {documentsQuery.error instanceof ApiError
                      ? documentsQuery.error.message
                      : "The documents could not be retrieved. Please try again."}
                  </p>

                  {page && (
                    <p className="text-xs text-muted-foreground">
                      Previously retrieved data is shown below.
                    </p>
                  )}

                  {correlationId && (
                    <p className="break-all font-mono text-xs text-muted-foreground">
                      Request ID: {correlationId}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  variant="outline"
                  disabled={!preferencesReady || documentsQuery.isFetching}
                  onClick={() => void documentsQuery.refetch()}
                >
                  Try again
                </Button>

                {offset > 0 && (
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => setOffset(0)}
                  >
                    Return to first page
                  </Button>
                )}
              </div>
            </div>
          )}

          {(!preferencesReady || (documentsQuery.isPending && !page)) && (
            <DocumentListLoading />
          )}

          {page && page.items.length > 0 && (
            <DocumentList
              documents={page.items}
              onSelectDocument={(documentId, trigger) => {
                documentTriggerRef.current = trigger;
                setSelectedDocumentId(documentId);
              }}
            />
          )}

          {page && page.items.length === 0 && (
            <div className="border-t px-5 py-12 text-center">
              <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
                <FileText
                  aria-hidden="true"
                  className="size-6 text-muted-foreground"
                />
              </div>

              <h3 className="mt-4 text-sm font-semibold">
                {page.total === 0
                  ? "No knowledge sources yet"
                  : "No documents on this page"}
              </h3>

              <p className="mx-auto mt-2 max-w-sm text-sm text-muted-foreground">
                {page.total === 0
                  ? "Documents added to the knowledge base will appear here."
                  : "Return to the first page to view available documents."}
              </p>

              {offset > 0 && (
                <Button
                  type="button"
                  variant="outline"
                  className="mt-4"
                  disabled={isTransitioning}
                  onClick={() => setOffset(0)}
                >
                  Return to first page
                </Button>
              )}
            </div>
          )}

          {page && (
            <DocumentPagination
              page={page}
              disabled={isTransitioning}
              onOffsetChange={setOffset}
            />
          )}
        </section>
      </PageContent>

      <DocumentDetailSheet
        documentId={selectedDocumentId}
        onClose={() => setSelectedDocumentId(null)}
        finalFocusRef={documentTriggerRef}
      />

      <DocumentUploadSheet
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploadSettled={() => setOffset(0)}
        finalFocusRef={uploadTriggerRef}
      />
    </>
  );
}
