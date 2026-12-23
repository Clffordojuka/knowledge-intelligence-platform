import {
  useId,
  useRef,
  useState,
} from "react";

import { useQuery } from "@tanstack/react-query";

import {
  ChevronDown,
  FileText,
  Files,
  LoaderCircle,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";

import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";

import {
  DocumentPagination,
} from "@/components/documents/document-pagination";

import { ApiError } from "@/lib/api/client";

import {
  documentListQueryOptions,
} from "@/lib/queries/documents";

import {
  getQuestionScopeLabel,
  isScopeEligible,
  isValidQuestionScope,
  removeScopeDocument,
  toggleScopeDocument,
  type QuestionScope,
  type ScopeDocument,
} from "@/lib/assistant/question-scope";

type QuestionScopeSelectorProps = {
  scope: QuestionScope;
  disabled?: boolean;
  onScopeChange: (scope: QuestionScope) => void;
};

const PAGE_SIZE = 10;

export function QuestionScopeSelector({
  scope,
  disabled = false,
  onScopeChange,
}: QuestionScopeSelectorProps) {
  const triggerRef =
    useRef<HTMLButtonElement | null>(null);

  const radioName = useId();

  const [open, setOpen] = useState(false);

  const [mode, setMode] =
    useState<"all" | "selected">("all");

  const [selected, setSelected] =
    useState<ScopeDocument[]>([]);

  const [offset, setOffset] = useState(0);

  const documentsQuery = useQuery({
    ...documentListQueryOptions({
      limit: PAGE_SIZE,
      offset,
    }),
    enabled: open && mode === "selected",
  });

  const page = documentsQuery.data;

  const draft: QuestionScope =
    mode === "all"
      ? { kind: "all" }
      : {
          kind: "selected",
          documents: selected,
        };

  function openSelector() {
    if (disabled) {
      return;
    }

    setMode(scope.kind);

    setSelected(
      scope.kind === "selected"
        ? [...scope.documents]
        : [],
    );

    setOffset(0);
    setOpen(true);
  }

  function applyScope() {
    if (disabled || !isValidQuestionScope(draft)) {
      return;
    }

    onScopeChange(draft);
    setOpen(false);
  }

  return (
    <>
      <Button
        ref={triggerRef}
        type="button"
        variant="outline"
        size="sm"
        disabled={disabled}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={openSelector}
        className="h-auto min-h-9 min-w-0 max-w-full whitespace-normal"
      >
        <Files aria-hidden="true" />
        <span className="min-w-0 text-left [overflow-wrap:anywhere]">
          {getQuestionScopeLabel(scope)}
        </span>
        <ChevronDown aria-hidden="true" />
      </Button>

      <Sheet
        open={open}
        onOpenChange={(nextOpen) => {
          if (!nextOpen) {
            setOpen(false);
          }
        }}
      >
        <SheetContent
          side="right"
          finalFocus={triggerRef}
          className="gap-0 overflow-hidden data-[side=right]:w-full data-[side=right]:sm:max-w-lg"
        >
          <SheetHeader className="shrink-0 border-b p-5 pr-12 sm:p-6 sm:pr-12">
            <SheetTitle className="text-lg font-semibold">
              Knowledge scope
            </SheetTitle>

            <SheetDescription>
              Choose which documents the Assistant searches.
            </SheetDescription>
          </SheetHeader>

          <div className="min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto overscroll-contain p-5 sm:p-6">
            <fieldset className="space-y-3">
              <legend className="mb-3 font-medium">
                Search scope
              </legend>

              <label className="flex cursor-pointer items-start gap-3 rounded-xl border p-4">
                <input
                  type="radio"
                  name={radioName}
                  value="all"
                  checked={mode === "all"}
                  onChange={() => setMode("all")}
                  className="mt-1 size-4 shrink-0 accent-foreground"
                />

                <span className="min-w-0 space-y-1">
                  <span className="block font-medium">
                    All knowledge sources
                  </span>

                  <span className="block text-xs leading-5 text-muted-foreground">
                    Search without a document filter.
                  </span>
                </span>
              </label>

              <label className="flex cursor-pointer items-start gap-3 rounded-xl border p-4">
                <input
                  type="radio"
                  name={radioName}
                  value="selected"
                  checked={mode === "selected"}
                  onChange={() => setMode("selected")}
                  className="mt-1 size-4 shrink-0 accent-foreground"
                />

                <span className="min-w-0 space-y-1">
                  <span className="block font-medium">
                    Selected documents
                  </span>

                  <span className="block text-xs leading-5 text-muted-foreground">
                    Restrict retrieval to specific indexed documents.
                  </span>
                </span>
              </label>
            </fieldset>

            {mode === "selected" && (
              <>
                <section className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-medium">
                      {selected.length} selected
                    </h3>

                    {selected.length > 0 && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setSelected([])}
                      >
                        Clear selection
                      </Button>
                    )}
                  </div>

                  {selected.length > 0 && (
                    <details className="min-w-0 rounded-lg border p-3">
                      <summary className="cursor-pointer text-sm font-medium">
                        Review selected documents
                      </summary>

                      <ul className="mt-3 divide-y">
                        {selected.map((document) => (
                          <li
                            key={document.id}
                            className="flex min-w-0 items-center gap-2 py-2"
                          >
                            <span className="min-w-0 flex-1 text-sm [overflow-wrap:anywhere]">
                              {document.filename}
                            </span>

                            <Button
                              type="button"
                              variant="ghost"
                              size="icon-sm"
                              aria-label={`Remove ${document.filename}`}
                              onClick={() =>
                                setSelected((current) =>
                                  removeScopeDocument(
                                    current,
                                    document.id,
                                  ),
                                )
                              }
                            >
                              <X aria-hidden="true" />
                            </Button>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                </section>

                {documentsQuery.isPending && (
                  <p
                    role="status"
                    className="flex items-center gap-2 text-sm text-muted-foreground"
                  >
                    <LoaderCircle
                      aria-hidden="true"
                      className="size-4 animate-spin motion-reduce:animate-none"
                    />
                    Loading knowledge sources...
                  </p>
                )}

                {documentsQuery.isError && (
                  <div
                    role="alert"
                    className="space-y-3 rounded-xl border border-destructive/30 p-4"
                  >
                    <p className="text-sm text-destructive">
                      Unable to load documents.
                    </p>

                    <p className="text-sm text-muted-foreground">
                      {documentsQuery.error instanceof ApiError
                        ? documentsQuery.error.message
                        : "Please try again."}
                    </p>

                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={documentsQuery.isFetching}
                      onClick={() =>
                        void documentsQuery.refetch()
                      }
                    >
                      Try again
                    </Button>
                  </div>
                )}

                {page && (
                  <section
                    aria-busy={documentsQuery.isFetching}
                    className="min-w-0 overflow-hidden rounded-xl border"
                  >
                    <div className="divide-y">
                      {page.items.length === 0 && (
                        <p className="p-4 text-sm text-muted-foreground">
                          No documents on this page.
                        </p>
                      )}

                      {page.items.map((document) => {
                        const eligible =
                          isScopeEligible(document);

                        const checked = selected.some(
                          (item) =>
                            item.id === document.id.toLowerCase(),
                        );

                        const unavailable =
                          documentsQuery.isPlaceholderData ||
                          documentsQuery.isFetching ||
                          documentsQuery.isError ||
                          (!eligible && !checked);

                        return (
                          <label
                            key={document.id}
                            className="flex min-w-0 items-start gap-3 p-4"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              disabled={unavailable}
                              onChange={() =>
                                setSelected((current) =>
                                  toggleScopeDocument(
                                    current,
                                    document,
                                  ),
                                )
                              }
                              className="mt-1 size-4 shrink-0 accent-foreground"
                            />

                            <FileText
                              aria-hidden="true"
                              className="mt-0.5 size-4 shrink-0 text-muted-foreground"
                            />

                            <span className="min-w-0 flex-1 space-y-1">
                              <span className="block text-sm font-medium [overflow-wrap:anywhere]">
                                {document.filename}
                              </span>

                              <span
                                className={
                                  eligible
                                    ? "block text-xs text-emerald-700 dark:text-emerald-400"
                                    : "block text-xs text-muted-foreground"
                                }
                              >
                                {eligible
                                  ? "Ready for retrieval"
                                  : "Not ready for retrieval"}
                              </span>
                            </span>
                          </label>
                        );
                      })}
                    </div>

                    <DocumentPagination
                      page={page}
                      disabled={
                        documentsQuery.isFetching ||
                        documentsQuery.isPlaceholderData
                      }
                      onOffsetChange={setOffset}
                    />
                  </section>
                )}
              </>
            )}
          </div>

          <div className="flex shrink-0 flex-wrap justify-end gap-2 border-t p-5 sm:p-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => setOpen(false)}
            >
              Cancel
            </Button>

            <Button
              type="button"
              disabled={
                disabled || !isValidQuestionScope(draft)
              }
              onClick={applyScope}
            >
              Apply scope
            </Button>
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
