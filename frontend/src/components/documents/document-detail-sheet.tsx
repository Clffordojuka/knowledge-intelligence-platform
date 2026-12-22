"use client";

import { useRef, type ReactNode, type RefObject } from "react";
import { AlertCircle, FileText, RefreshCw } from "lucide-react";

import { DocumentStatusBadge } from "@/components/documents/document-status-badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  useDocumentDetail,
  useRetryDocumentIndexing,
} from "@/hooks/use-documents";
import { getDocumentIndexingAction } from "@/lib/documents/indexing-action";
import { ApiError } from "@/lib/api/client";
import {
  formatDocumentDateTime,
  formatDocumentType,
  formatFileSize,
} from "@/lib/documents/formatting";

type DocumentDetailSheetProps = {
  documentId: string | null;
  onClose: () => void;
  finalFocusRef: RefObject<HTMLButtonElement | null>;
};

const numberFormatter = new Intl.NumberFormat("en-GB");

function formatOptionalNumber(value: number | null): string {
  return value === null
    ? "Not available"
    : numberFormatter.format(value);
}

function MetadataField({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-1 py-3">
      <dt className="text-sm text-muted-foreground">
        {label}
      </dt>

      <dd className="min-w-0 max-w-full text-right text-sm font-medium [overflow-wrap:anywhere]">
        {children}
      </dd>
    </div>
  );
}

export function DocumentDetailSheet({
  documentId,
  onClose,
  finalFocusRef,
}: DocumentDetailSheetProps) {
  const detailQuery = useDocumentDetail(documentId);
  const document = detailQuery.data;
  const indexingMutation = useRetryDocumentIndexing();
  const indexingLock = useRef(false);

  const indexingAction = document
    ? getDocumentIndexingAction(document)
    : null;

  const isCurrentIndexingRequest =
    document !== undefined &&
    indexingMutation.variables === document.id;

  const indexingPending =
    isCurrentIndexingRequest && indexingMutation.isPending;

  const indexingError =
    isCurrentIndexingRequest && indexingMutation.isError
      ? indexingMutation.error
      : null;

  const indexingResult =
    isCurrentIndexingRequest && indexingMutation.isSuccess
      ? indexingMutation.data
      : null;

  const indexingCompleted =
    indexingResult?.indexing_status === "completed";

  async function handleIndexing() {
    if (
      !document ||
      !indexingAction ||
      detailQuery.isFetching ||
      detailQuery.isError ||
      indexingMutation.isPending ||
      indexingLock.current
    ) {
      return;
    }

    indexingLock.current = true;

    try {
      await indexingMutation.mutateAsync(document.id);
    } catch {
      // The mutation exposes structured error feedback below.
    } finally {
      indexingLock.current = false;
    }
  }

  const correlationId =
    detailQuery.error instanceof ApiError
      ? detailQuery.error.correlationId
      : undefined;

  return (
    <Sheet
      open={documentId !== null}
      onOpenChange={(open) => {
        if (
          !open &&
          !indexingLock.current &&
          !indexingMutation.isPending
        ) {
          indexingMutation.reset();
          onClose();
        }
      }}
    >
      <SheetContent
        side="right"
        finalFocus={finalFocusRef}
        showCloseButton={!indexingMutation.isPending}
        className="gap-0 overflow-hidden data-[side=right]:w-full data-[side=right]:sm:max-w-lg"
      >
        <SheetHeader className="shrink-0 border-b p-5 pr-12 sm:p-6 sm:pr-12">
          <SheetTitle className="text-lg font-semibold">
            Document details
          </SheetTitle>

          <SheetDescription>
            Inspect document metadata, processing and indexing status.
          </SheetDescription>
        </SheetHeader>

        <div
          className="min-h-0 min-w-0 flex-1 space-y-6 overflow-y-auto overscroll-contain p-5 sm:p-6"
          aria-busy={detailQuery.isFetching}
        >
          {documentId !== null &&
            detailQuery.isPending &&
            !document && (
              <div role="status" className="space-y-4">
                <span className="sr-only">
                  Loading document details.
                </span>

                {Array.from({ length: 4 }, (_, index) => (
                  <div
                    key={index}
                    aria-hidden="true"
                    className="h-16 animate-pulse rounded-lg bg-muted motion-reduce:animate-none"
                  />
                ))}
              </div>
            )}

          {detailQuery.isError && (
            <div
              role="alert"
              className="space-y-3 rounded-lg border border-destructive/20 bg-destructive/5 p-4"
            >
              <div className="flex items-center gap-2 text-destructive">
                <AlertCircle
                  aria-hidden="true"
                  className="size-5"
                />

                <h3 className="font-medium">
                  Unable to load document details
                </h3>
              </div>

              <p className="text-sm text-muted-foreground">
                {detailQuery.error instanceof ApiError
                  ? detailQuery.error.message
                  : "The document details could not be retrieved."}
              </p>

              {document && (
                <p className="text-xs text-muted-foreground">
                  Previously retrieved metadata is shown below.
                </p>
              )}

              {correlationId && (
                <p className="break-all font-mono text-xs text-muted-foreground">
                  Request ID: {correlationId}
                </p>
              )}

              <Button
                type="button"
                variant="outline"
                disabled={detailQuery.isFetching}
                onClick={() => void detailQuery.refetch()}
              >
                Try again
              </Button>
            </div>
          )}

          {document && (
            <>
              <section className="flex min-w-0 items-start gap-3">
                <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-muted">
                  <FileText
                    aria-hidden="true"
                    className="size-6 text-muted-foreground"
                  />
                </div>

                <div className="min-w-0 flex-1 space-y-1">
                  <h3 className="whitespace-normal font-semibold [overflow-wrap:anywhere]">
                    {document.filename}
                  </h3>

                  <p className="whitespace-normal text-sm text-muted-foreground [overflow-wrap:anywhere]">
                    {formatDocumentType(document.content_type)}
                    {" · "}
                    {formatFileSize(document.file_size_bytes)}
                  </p>
                </div>
              </section>

              <section
                aria-label="Document lifecycle"
                className="grid gap-3 sm:grid-cols-2"
              >
                <div className="space-y-3 rounded-xl border p-4">
                  <h3 className="text-xs font-medium text-muted-foreground">
                    Document processing
                  </h3>

                  <DocumentStatusBadge
                    status={document.status}
                    kind="processing"
                  />
                </div>

                <div className="space-y-3 rounded-xl border p-4">
                  <h3 className="text-xs font-medium text-muted-foreground">
                    Vector indexing
                  </h3>

                  <DocumentStatusBadge
                    status={document.indexing_status}
                    kind="indexing"
                  />
                </div>
              </section>

              {(indexingAction ||
                indexingPending ||
                indexingError ||
                indexingResult) && (
                <section
                  aria-label="Indexing actions"
                  className="space-y-3 rounded-xl border p-4"
                >
                  {indexingAction && !indexingPending && !indexingCompleted && (
                    <p className="text-sm text-muted-foreground">
                      {indexingAction === "retry"
                        ? "Indexing failed. Retry without uploading the document again."
                        : "This document has extracted chunks ready for indexing."}
                    </p>
                  )}

                  {indexingPending && (
                    <p
                      role="status"
                      className="text-sm text-muted-foreground"
                    >
                      Indexing document. Its status will refresh
                      when the request finishes.
                    </p>
                  )}

                  {indexingResult && (
                    <p
                      role="status"
                      className="text-sm font-medium"
                    >
                      {indexingCompleted
                        ? "Document indexing completed successfully."
                        : "Indexing request finished. Review the current status."}
                    </p>
                  )}

                  {indexingError && (
                    <div
                      role="alert"
                      className="space-y-2 rounded-lg border border-destructive/20 bg-destructive/5 p-3"
                    >
                      <p className="text-sm font-medium text-destructive">
                        Indexing request unsuccessful
                      </p>

                      <p className="text-sm text-muted-foreground">
                        {indexingError instanceof ApiError
                          ? indexingError.message
                          : "The indexing outcome could not be confirmed."}
                      </p>

                      {indexingError instanceof ApiError &&
                        indexingError.correlationId && (
                          <p className="break-all font-mono text-xs text-muted-foreground">
                            Request ID: {indexingError.correlationId}
                          </p>
                        )}
                    </div>
                  )}

                  {(indexingPending ||
                    (indexingAction && !indexingCompleted)) && (
                    <Button
                      type="button"
                      className="w-full sm:w-auto"
                      disabled={
                        indexingMutation.isPending ||
                        detailQuery.isFetching ||
                        detailQuery.isError
                      }
                      onClick={() => void handleIndexing()}
                    >
                      <RefreshCw
                        aria-hidden="true"
                        className={
                          indexingPending
                            ? "size-4 animate-spin motion-reduce:animate-none"
                            : "size-4"
                        }
                      />
                      {indexingPending
                        ? "Indexing..."
                        : indexingAction === "retry"
                          ? "Retry indexing"
                          : "Index document"}
                    </Button>
                  )}
                </section>
              )}

              <section className="space-y-2">
                <h3 className="font-semibold">
                  Extraction metadata
                </h3>

                <dl className="divide-y rounded-xl border px-4">
                  <MetadataField label="Chunks">
                    {numberFormatter.format(document.chunk_count)}
                  </MetadataField>

                  <MetadataField label="Page count">
                    {formatOptionalNumber(document.page_count)}
                  </MetadataField>

                  <MetadataField label="Extracted characters">
                    {formatOptionalNumber(document.extracted_char_count)}
                  </MetadataField>
                </dl>
              </section>

              <section className="space-y-2">
                <h3 className="font-semibold">
                  File information
                </h3>

                <dl className="divide-y rounded-xl border px-4">
                  <MetadataField label="Content type">
                    {document.content_type}
                  </MetadataField>

                  <MetadataField label="Size">
                    {formatFileSize(document.file_size_bytes)}
                  </MetadataField>

                  <MetadataField label="Size in bytes">
                    {numberFormatter.format(document.file_size_bytes)}
                  </MetadataField>

                  <MetadataField label="Created (UTC)">
                    <time dateTime={document.created_at}>
                      {formatDocumentDateTime(document.created_at)}
                    </time>
                  </MetadataField>

                  <MetadataField label="Last updated (UTC)">
                    <time dateTime={document.updated_at}>
                      {formatDocumentDateTime(document.updated_at)}
                    </time>
                  </MetadataField>
                </dl>
              </section>

              <section className="space-y-2">
                <h3 className="font-semibold">
                  Document ID
                </h3>

                <div className="rounded-lg border bg-muted/30 p-3">
                  <code className="block break-all text-xs">
                    {document.id}
                  </code>
                </div>
              </section>
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
