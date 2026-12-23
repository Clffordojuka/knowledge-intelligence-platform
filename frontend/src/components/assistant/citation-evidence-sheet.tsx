import { useState, type RefObject } from "react";

import {
  Check,
  Copy,
  FileText,
} from "lucide-react";

import { Button } from "@/components/ui/button";

import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";

import type {
  Citation,
} from "@/lib/api/contracts/questions";

import {
  formatCitationPageReference,
} from "@/lib/assistant/citation-format";

type CitationEvidenceSheetProps = {
  citation: Citation | null;
  open: boolean;
  onClose: () => void;
  finalFocusRef: RefObject<HTMLButtonElement | null>;
};

function MetadataField({
  label,
  value,
}: {
  label: string;
  value: string;
}) {
  return (
    <div className="grid min-w-0 gap-1 py-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] sm:items-start sm:gap-3">
      <dt className="text-sm text-muted-foreground">
        {label}
      </dt>

      <dd className="min-w-0 text-sm font-medium [overflow-wrap:anywhere] sm:text-right">
        {value}
      </dd>
    </div>
  );
}

function CitationEvidenceContent({
  citation,
}: {
  citation: Citation;
}) {
  const [copyState, setCopyState] = useState<
    "idle" | "copying" | "copied" | "failed"
  >("idle");

  async function copyEvidence() {
    if (copyState === "copying") {
      return;
    }

    setCopyState("copying");

    try {
      if (!navigator.clipboard) {
        throw new Error("Clipboard unavailable.");
      }

      await navigator.clipboard.writeText(citation.evidence);

      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
  }

  return (
    <div className="min-h-0 min-w-0 flex-1 space-y-6 overflow-y-auto overscroll-contain p-5 sm:p-6">
      <section className="flex min-w-0 items-start gap-3">
        <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-muted">
          <FileText
            aria-hidden="true"
            className="size-6 text-muted-foreground"
          />
        </div>

        <div className="min-w-0 flex-1 space-y-2">
          <h3 className="font-semibold [overflow-wrap:anywhere]">
            {citation.filename}
          </h3>

          <span className="inline-flex rounded-md border px-2 py-1 text-xs font-medium">
            Citation {citation.citation_id}
          </span>
        </div>
      </section>

      <section className="space-y-3">
        <h3 className="font-semibold">
          Source provenance
        </h3>

        <dl className="min-w-0 divide-y rounded-xl border px-4">
          <MetadataField
            label="Section"
            value={
              citation.section_title?.trim()
                ? citation.section_title
                : "Not available"
            }
          />

          <MetadataField
            label="Page reference"
            value={formatCitationPageReference(
              citation.page_start,
              citation.page_end,
            )}
          />

          <MetadataField
            label="Associated chunks"
            value={String(citation.chunk_ids.length)}
          />
        </dl>
      </section>

      <section className="min-w-0 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="font-semibold">
            Supporting evidence
          </h3>

          <Button
            type="button"
            variant="outline"
            size="sm"
            className="min-h-9"
            disabled={copyState === "copying"}
            onClick={() => void copyEvidence()}
          >
            {copyState === "copied" ? (
              <Check aria-hidden="true" />
            ) : (
              <Copy aria-hidden="true" />
            )}

            {copyState === "copied"
              ? "Copied"
              : "Copy evidence"}
          </Button>
        </div>

        <div className="min-w-0 rounded-xl border bg-muted/30 p-4">
          <p className="whitespace-pre-wrap text-sm leading-7 [overflow-wrap:anywhere]">
            {citation.evidence}
          </p>
        </div>

        <p
          role="status"
          className="text-xs text-muted-foreground"
        >
          {copyState === "copied" &&
            "Evidence copied to clipboard."}

          {copyState === "failed" &&
            "Copy unavailable. Select and copy the evidence manually."}
        </p>
      </section>

      <section className="min-w-0 space-y-4">
        <h3 className="font-semibold">
          Source identifiers
        </h3>

        <div className="min-w-0 space-y-2">
          <h4 className="text-sm text-muted-foreground">
            Document ID
          </h4>

          <p className="rounded-lg border p-3 font-mono text-xs [overflow-wrap:anywhere]">
            {citation.document_id}
          </p>
        </div>

        <div className="min-w-0 space-y-2">
          <h4 className="text-sm text-muted-foreground">
            Chunk IDs
          </h4>

          {citation.chunk_ids.length > 0 ? (
            <ul className="min-w-0 divide-y rounded-lg border">
              {citation.chunk_ids.map((chunkId, index) => (
                <li
                  key={`${chunkId}-${index}`}
                  className="min-w-0 p-3 font-mono text-xs [overflow-wrap:anywhere]"
                >
                  {chunkId}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">
              No chunk identifiers were provided.
            </p>
          )}
        </div>
      </section>

      <p className="text-xs leading-5 text-muted-foreground">
        This passage was returned as supporting evidence
        for the answer. It is not a full document preview.
      </p>
    </div>
  );
}

export function CitationEvidenceSheet({
  citation,
  open,
  onClose,
  finalFocusRef,
}: CitationEvidenceSheetProps) {
  return (
    <Sheet
      open={open && citation !== null}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          onClose();
        }
      }}
    >
      <SheetContent
        side="right"
        finalFocus={finalFocusRef}
        className="gap-0 overflow-hidden data-[side=right]:w-full data-[side=right]:sm:max-w-lg"
      >
        <SheetHeader className="shrink-0 border-b p-5 pr-12 sm:p-6 sm:pr-12">
          <SheetTitle className="text-lg font-semibold">
            Citation evidence
          </SheetTitle>

          <SheetDescription>
            Inspect the supporting passage returned with this answer.
          </SheetDescription>
        </SheetHeader>

        {citation && (
          <CitationEvidenceContent
            key={citation.citation_id}
            citation={citation}
          />
        )}
      </SheetContent>
    </Sheet>
  );
}
