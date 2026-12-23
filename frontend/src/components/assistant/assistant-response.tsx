import { useRef, useState } from "react";

import {
  Check,
  Copy,
  FileText,
  ChevronRight,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { CitationEvidenceSheet } from "./citation-evidence-sheet";

import type {
  QuestionAnswerResponse,
} from "@/lib/api/contracts/questions";

import {
  getQuestionScopeLabel,
  type QuestionScope,
} from "@/lib/assistant/question-scope";

import {
  parseAnswerBlocks,
  parseCitationReferences,
} from "@/lib/assistant/answer-format";

type AnswerTextProps = {
  text: string;
  citationIds: readonly string[];
  onCitationSelect: (citationId: string, trigger: HTMLButtonElement) => void;
};

function AnswerText({
  text,
  citationIds,
  onCitationSelect,
}: AnswerTextProps) {
  const segments = parseCitationReferences(
    text,
    citationIds,
  );

  return (
    <>
      {segments.map((segment, index) =>
        segment.kind === "citation" ? (
          <button
            key={index}
            type="button"
            aria-label={`Inspect citation ${segment.citationId}`}
            onClick={(event) =>
              onCitationSelect(
                segment.citationId,
                event.currentTarget,
              )
            }
            className="inline rounded border bg-muted px-1 py-0.5 text-xs font-semibold text-foreground transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {segment.text}
          </button>
        ) : (
          <span key={index}>{segment.text}</span>
        ),
      )}
    </>
  );
}

function FormattedAnswer({
  text,
  citationIds,
  onCitationSelect,
}: AnswerTextProps) {
  const blocks = parseAnswerBlocks(text);

  function renderText(value: string) {
    return (
      <AnswerText
        text={value}
        citationIds={citationIds}
        onCitationSelect={onCitationSelect}
      />
    );
  }

  return (
    <div className="min-w-0 space-y-4 text-sm leading-7 [overflow-wrap:anywhere]">
      {blocks.map((block, index) => {
        if (block.kind === "literal") {
          return (
            <p
              key={index}
              className="whitespace-pre-wrap"
            >
              {block.text}
            </p>
          );
        }

        if (block.kind === "heading") {
          const Heading =
            block.level === 1
              ? "h3"
              : block.level === 2
                ? "h4"
                : block.level === 3
                  ? "h5"
                  : "h6";

          return (
            <Heading
              key={index}
              className="font-semibold"
            >
              {renderText(block.text)}
            </Heading>
          );
        }

        if (block.kind === "list") {
          const List = block.ordered ? "ol" : "ul";

          return (
            <List
              key={index}
              className="min-w-0 space-y-2"
            >
              {block.items.map((item, itemIndex) => (
                <li
                  key={itemIndex}
                  className="flex min-w-0 items-start gap-3"
                >
                  <span className="shrink-0 font-medium text-muted-foreground">
                    {block.ordered
                      ? item.marker
                      : "\u2022"}
                  </span>

                  <span className="min-w-0">
                    {renderText(item.text)}
                  </span>
                </li>
              ))}
            </List>
          );
        }

        return (
          <p
            key={index}
            className="whitespace-pre-wrap"
          >
            {renderText(block.text)}
          </p>
        );
      })}
    </div>
  );
}

type AssistantResponseProps = {
  question: string;
  response: QuestionAnswerResponse;
  scope: QuestionScope;
};

type CopyState =
  | "idle"
  | "copying"
  | "copied"
  | "failed";

export function AssistantResponse({
  question,
  response,
  scope,
}: AssistantResponseProps) {
  const finalFocusRef =
    useRef<HTMLButtonElement | null>(null);

  const [selectedCitationId, setSelectedCitationId] =
    useState<string | null>(null);

  const [citationOpen, setCitationOpen] =
    useState(false);

  const [copyState, setCopyState] =
    useState<CopyState>("idle");

  const citations = response.citations;

  const citationIds = citations.map(
    (citation) => citation.citation_id,
  );

  const answered = response.status === "answered";

  const selectedCitation =
    citations.find(
      (citation) =>
        citation.citation_id === selectedCitationId,
    ) ?? null;

  function inspectCitation(
    citationId: string,
    trigger: HTMLButtonElement,
  ) {
    if (!citationIds.includes(citationId)) {
      return;
    }

    finalFocusRef.current = trigger;

    setSelectedCitationId(citationId);
    setCitationOpen(true);
  }

  async function copyAnswer() {
    if (copyState === "copying") {
      return;
    }

    setCopyState("copying");

    try {
      if (!navigator.clipboard) {
        throw new Error("Clipboard unavailable.");
      }

      // Preserve the backend's exact answer, not rendered markup.
      await navigator.clipboard.writeText(response.answer);

      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
  }

  return (
    <section
      aria-label="Question result"
      className="min-w-0"
    >
      <p role="status" className="sr-only">
        {answered
          ? "Answer and supporting sources are available."
          : "Insufficient evidence to answer the question."}
      </p>

      <div
        className={
          citations.length > 0
            ? "grid min-w-0 gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,20rem)]"
            : "grid min-w-0 gap-6"
        }
      >
        <article className="min-w-0 rounded-xl border bg-card text-card-foreground shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b p-5">
            <h2 className="font-semibold">
              Answer
            </h2>

            <span
              className={
                answered
                  ? "rounded-full bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-700 dark:text-emerald-400"
                  : "rounded-full bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-700 dark:text-amber-400"
              }
            >
              {answered
                ? "Answered"
                : "Insufficient evidence"}
            </span>
          </div>

          <div className="min-w-0 space-y-5 p-5 sm:p-6">
            <div className="space-y-2">
              <h3 className="text-xs font-medium text-muted-foreground">
                Question
              </h3>

              <p className="whitespace-pre-wrap text-sm font-medium leading-6 [overflow-wrap:anywhere]">
                {question}
              </p>
            </div>

            <div className="min-w-0 space-y-2">
              <h3 className="text-xs font-medium text-muted-foreground">
                Knowledge scope
              </h3>

              <p className="text-sm font-medium">
                {getQuestionScopeLabel(scope)}
              </p>

              {scope.kind === "selected" && (
                <ul className="min-w-0 space-y-2 rounded-lg border p-3">
                  {scope.documents.map((document) => (
                    <li
                      key={document.id}
                      className="flex min-w-0 items-start gap-2 text-sm text-muted-foreground"
                    >
                      <FileText
                        aria-hidden="true"
                        className="mt-0.5 size-4 shrink-0"
                      />

                      <span className="min-w-0 [overflow-wrap:anywhere]">
                        {document.filename}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="border-t pt-5">
              <FormattedAnswer
                text={response.answer}
                citationIds={citationIds}
                onCitationSelect={inspectCitation}
              />
            </div>

            {citations.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-muted-foreground">
                  Supporting citations
                </span>

                {citations.map((citation) => (
                  <Button
                    key={citation.citation_id}
                    type="button"
                    variant="outline"
                    size="sm"
                    className="min-h-8"
                    onClick={(event) =>
                      inspectCitation(
                        citation.citation_id,
                        event.currentTarget,
                      )
                    }
                    aria-label={`Inspect citation ${citation.citation_id}`}
                  >
                    {citation.citation_id}
                  </Button>
                ))}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t px-5 py-4 sm:px-6">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="min-h-9"
              disabled={copyState === "copying"}
              onClick={() => void copyAnswer()}
            >
              {copyState === "copied" ? (
                <Check aria-hidden="true" />
              ) : (
                <Copy aria-hidden="true" />
              )}

              {copyState === "copied"
                ? "Copied"
                : "Copy answer"}
            </Button>

            <span
              role="status"
              className="text-xs text-muted-foreground"
            >
              {copyState === "copied" &&
                "Answer copied to clipboard."}

              {copyState === "failed" &&
                "Copy unavailable. Select and copy the answer manually."}
            </span>
          </div>
        </article>

        {citations.length > 0 && (
          <aside className="min-w-0 self-start rounded-xl border bg-card text-card-foreground shadow-sm">
            <div className="space-y-1 border-b p-5">
              <h2 className="font-semibold">
                Supporting sources
              </h2>

              <p className="text-xs text-muted-foreground">
                {citations.length}
                {" "}
                {citations.length === 1
                  ? "citation"
                  : "citations"}
              </p>
            </div>

            <div className="min-w-0 divide-y">
              {citations.map((citation) => (
                <button
                  key={citation.citation_id}
                  type="button"
                  onClick={(event) =>
                    inspectCitation(
                      citation.citation_id,
                      event.currentTarget,
                    )
                  }
                  aria-label={`Inspect citation ${citation.citation_id}: ${citation.filename}`}
                  className="flex w-full min-w-0 items-start gap-3 p-4 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                >
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted">
                    <FileText
                      aria-hidden="true"
                      className="size-4 text-muted-foreground"
                    />
                  </span>

                  <span className="min-w-0 flex-1 space-y-2">
                    <span className="block text-sm font-medium [overflow-wrap:anywhere]">
                      {citation.filename}
                    </span>

                    <span className="flex flex-wrap items-center gap-2">
                      <span className="rounded-md border px-1.5 py-0.5 text-xs font-medium">
                        {citation.citation_id}
                      </span>

                      {citation.section_title && (
                        <span className="min-w-0 text-xs text-muted-foreground [overflow-wrap:anywhere]">
                          {citation.section_title}
                        </span>
                      )}
                    </span>
                  </span>

                  <ChevronRight
                    aria-hidden="true"
                    className="mt-1.5 size-4 shrink-0 text-muted-foreground"
                  />
                </button>
              ))}
            </div>
          </aside>
        )}
      </div>

      <CitationEvidenceSheet
        citation={selectedCitation}
        open={citationOpen}
        onClose={() => setCitationOpen(false)}
        finalFocusRef={finalFocusRef}
      />
    </section>
  );
}
