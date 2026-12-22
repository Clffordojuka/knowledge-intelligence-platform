"use client";

import {
  useId,
  useRef,
  useState,
  type FormEvent,
  type RefObject,
} from "react";

import {
  AlertCircle,
  CheckCircle2,
  FileText,
  LoaderCircle,
  UploadCloud,
} from "lucide-react";

import { DocumentStatusBadge } from "@/components/documents/document-status-badge";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { useUploadDocument } from "@/hooks/use-documents";
import { ApiError } from "@/lib/api/client";
import {
  formatDocumentType,
  formatFileSize,
} from "@/lib/documents/formatting";
import {
  DOCUMENT_UPLOAD_ACCEPT,
  validateDocumentUpload,
} from "@/lib/documents/upload-validation";

type DocumentUploadSheetProps = {
  open: boolean;
  onClose: () => void;
  onUploadSettled: () => void;
  finalFocusRef: RefObject<HTMLButtonElement | null>;
};

function getUploadErrorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return "The upload outcome could not be confirmed. Refresh the document library before trying again.";
  }

  switch (error.status) {
    case 409:
      return "A document with identical file contents already exists in the knowledge base.";

    case 413:
      return "The file exceeds the backend upload size limit.";

    case 422:
      return "Document processing could not be completed. The file may already have been stored. Review the document library before submitting it again.";

    case 400:
      return error.message;

    default:
      return "The upload outcome could not be confirmed. Review the document library before trying again.";
  }
}

export function DocumentUploadSheet({
  open,
  onClose,
  onUploadSettled,
  finalFocusRef,
}: DocumentUploadSheetProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const submissionLock = useRef(false);

  const [file, setFile] = useState<File | null>(null);

  const uploadMutation = useUploadDocument();

  const validationError = file
    ? validateDocumentUpload(file)
    : null;

  const document = uploadMutation.data;

  const fullyIndexed =
    document?.status === "completed" &&
    document.indexing_status === "completed";

  const correlationId =
    uploadMutation.error instanceof ApiError
      ? uploadMutation.error.correlationId
      : undefined;

  function resetSelection() {
    setFile(null);
    uploadMutation.reset();

    if (inputRef.current) {
      inputRef.current.value = "";
    }
  }

  function handleClose() {
    if (uploadMutation.isPending || submissionLock.current) {
      return;
    }

    resetSelection();
    onClose();
  }

  async function handleSubmit(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    if (
      !file ||
      validateDocumentUpload(file) ||
      uploadMutation.isPending ||
      submissionLock.current
    ) {
      return;
    }

    submissionLock.current = true;

    try {
      await uploadMutation.mutateAsync(file);
    } catch {
      // The mutation retains the structured error for display.
    } finally {
      submissionLock.current = false;
      onUploadSettled();
    }
  }

  return (
    <Sheet
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          handleClose();
        }
      }}
    >
      <SheetContent
        side="right"
        finalFocus={finalFocusRef}
        showCloseButton={!uploadMutation.isPending}
        className="gap-0 overflow-hidden data-[side=right]:w-full data-[side=right]:sm:max-w-lg"
      >
        <SheetHeader className="shrink-0 border-b p-5 pr-12 sm:p-6 sm:pr-12">
          <SheetTitle className="text-lg font-semibold">
            Upload document
          </SheetTitle>

          <SheetDescription>
            Add a PDF or TXT document to your knowledge base.
          </SheetDescription>
        </SheetHeader>

        <div className="min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain p-5 sm:p-6">
          {document ? (
            <div className="space-y-5">
              <section
                role="status"
                className="space-y-3 rounded-xl border bg-muted/20 p-4"
              >
                <div className="flex items-center gap-2">
                  {fullyIndexed ? (
                    <CheckCircle2
                      aria-hidden="true"
                      className="size-5 shrink-0 text-emerald-600 dark:text-emerald-400"
                    />
                  ) : (
                    <AlertCircle
                      aria-hidden="true"
                      className="size-5 shrink-0 text-amber-600 dark:text-amber-400"
                    />
                  )}

                  <h3 className="font-semibold">
                    {fullyIndexed
                      ? "Document ready"
                      : "Document uploaded"}
                  </h3>
                </div>

                <p className="text-sm text-muted-foreground">
                  {fullyIndexed
                    ? "Document processing and vector indexing completed successfully."
                    : "The document was uploaded, but processing or indexing is not fully completed. Review the lifecycle states below."}
                </p>
              </section>

              <div className="flex min-w-0 items-start gap-3 rounded-xl border p-4">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
                  <FileText
                    aria-hidden="true"
                    className="size-5 text-muted-foreground"
                  />
                </div>

                <div className="min-w-0 flex-1 space-y-1">
                  <p className="font-medium whitespace-normal [overflow-wrap:anywhere]">
                    {document.filename}
                  </p>

                  <p className="text-sm text-muted-foreground">
                    {formatDocumentType(document.content_type)}
                    {" · "}
                    {formatFileSize(document.file_size_bytes)}
                  </p>
                </div>
              </div>

              <dl className="divide-y rounded-xl border px-4">
                <div className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <dt className="text-sm text-muted-foreground">
                    Processing
                  </dt>
                  <dd>
                    <DocumentStatusBadge
                      status={document.status}
                      kind="processing"
                    />
                  </dd>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <dt className="text-sm text-muted-foreground">
                    Indexing
                  </dt>
                  <dd>
                    <DocumentStatusBadge
                      status={document.indexing_status}
                      kind="indexing"
                    />
                  </dd>
                </div>

                <div className="flex items-center justify-between gap-2 py-3">
                  <dt className="text-sm text-muted-foreground">
                    Chunks
                  </dt>
                  <dd className="font-medium tabular-nums">
                    {document.chunk_count}
                  </dd>
                </div>
              </dl>

              <div className="flex flex-wrap justify-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={resetSelection}
                >
                  Upload another
                </Button>

                <Button
                  type="button"
                  onClick={handleClose}
                >
                  Done
                </Button>
              </div>
            </div>
          ) : (
            <form
              className="space-y-5"
              onSubmit={(event) => void handleSubmit(event)}
              aria-busy={uploadMutation.isPending}
            >
              <div className="space-y-4 rounded-xl border border-dashed p-5">
                <div className="flex flex-col items-center gap-2 text-center">
                  <div className="flex size-12 items-center justify-center rounded-xl bg-muted">
                    <UploadCloud
                      aria-hidden="true"
                      className="size-6 text-muted-foreground"
                    />
                  </div>

                  <label
                    htmlFor={inputId}
                    className="font-medium"
                  >
                    Choose a document
                  </label>

                  <p
                    id={`${inputId}-requirements`}
                    className="text-xs text-muted-foreground"
                  >
                    PDF or TXT files, up to 10 MiB.
                  </p>
                </div>

                <input
                  ref={inputRef}
                  id={inputId}
                  type="file"
                  accept={DOCUMENT_UPLOAD_ACCEPT}
                  aria-describedby={`${inputId}-requirements`}
                  aria-invalid={Boolean(validationError)}
                  disabled={uploadMutation.isPending}
                  className="block w-full min-w-0 rounded-lg border bg-background p-2 text-sm file:mr-3 file:rounded-md file:border-0 file:bg-muted file:px-3 file:py-2 file:font-medium file:text-foreground disabled:opacity-50"
                  onChange={(event) => {
                    uploadMutation.reset();
                    setFile(event.target.files?.[0] ?? null);
                  }}
                />
              </div>

              {file && (
                <div className="flex min-w-0 items-start gap-3 rounded-xl border p-4">
                  <FileText
                    aria-hidden="true"
                    className="mt-0.5 size-5 shrink-0 text-muted-foreground"
                  />

                  <div className="min-w-0 flex-1 space-y-1">
                    <p className="text-sm font-medium whitespace-normal [overflow-wrap:anywhere]">
                      {file.name}
                    </p>

                    <p className="text-xs text-muted-foreground">
                      {formatFileSize(file.size)}
                    </p>
                  </div>

                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    disabled={uploadMutation.isPending}
                    onClick={resetSelection}
                  >
                    Remove
                  </Button>
                </div>
              )}

              {validationError && (
                <p
                  role="alert"
                  className="rounded-lg border border-destructive/20 bg-destructive/5 p-3 text-sm text-destructive"
                >
                  {validationError}
                </p>
              )}

              {uploadMutation.isError && (
                <div
                  role="alert"
                  className="space-y-2 rounded-lg border border-destructive/20 bg-destructive/5 p-4"
                >
                  <h3 className="font-medium text-destructive">
                    Upload not completed
                  </h3>

                  <p className="text-sm text-muted-foreground">
                    {getUploadErrorMessage(uploadMutation.error)}
                  </p>

                  {correlationId && (
                    <p className="break-all font-mono text-xs text-muted-foreground">
                      Request ID: {correlationId}
                    </p>
                  )}
                </div>
              )}

              {uploadMutation.isPending ? (
                <div
                  role="status"
                  className="space-y-2 rounded-xl border bg-muted/30 p-4"
                >
                  <div className="flex items-center gap-2">
                    <LoaderCircle
                      aria-hidden="true"
                      className="size-5 animate-spin motion-reduce:animate-none"
                    />

                    <p className="text-sm font-medium">
                      Uploading and processing...
                    </p>
                  </div>

                  <p className="text-xs text-muted-foreground">
                    This may take some time. Avoid closing or
                    refreshing the page while the backend processes
                    the document.
                  </p>
                </div>
              ) : (
                <p className="text-xs leading-relaxed text-muted-foreground">
                  The backend validates, processes and indexes the
                  selected document after submission.
                </p>
              )}

              <div className="flex flex-wrap justify-end gap-2 border-t pt-4">
                <Button
                  type="button"
                  variant="outline"
                  disabled={uploadMutation.isPending}
                  onClick={handleClose}
                >
                  Cancel
                </Button>

                <Button
                  type="submit"
                  disabled={
                    !file ||
                    Boolean(validationError) ||
                    uploadMutation.isPending ||
                    uploadMutation.isError
                  }
                >
                  {uploadMutation.isPending ? (
                    <LoaderCircle
                      aria-hidden="true"
                      className="animate-spin motion-reduce:animate-none"
                    />
                  ) : (
                    <UploadCloud aria-hidden="true" />
                  )}

                  {uploadMutation.isPending
                    ? "Processing..."
                    : "Upload document"}
                </Button>
              </div>
            </form>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
