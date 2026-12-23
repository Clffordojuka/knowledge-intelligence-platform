"use client";

import { useEffect, useState } from "react";

import {
  AlertCircle,
  BrainCircuit,
  Info,
} from "lucide-react";

import {
  getQuestionScopeLabel,
  type QuestionScope,
} from "@/lib/assistant/question-scope";

import {
  createQuestionRequestCoordinator,
  type QuestionRequestState,
} from "@/lib/assistant/question-request";

import { QuestionComposer } from "./question-composer";
import { AssistantResponse } from "./assistant-response";

export function AssistantWorkspace() {
  const [question, setQuestion] = useState("");

  const [scope, setScope] = useState<QuestionScope>({
    kind: "all",
  });

  const [state, setState] =
    useState<QuestionRequestState>({ kind: "idle" });

  const [coordinator] = useState(() =>
    createQuestionRequestCoordinator(setState),
  );

  useEffect(() => {
    return () => {
      coordinator.cancel({ notify: false });
    };
  }, [coordinator]);

  return (
    <div className="mx-auto flex w-full min-w-0 max-w-6xl flex-col gap-6">
      <QuestionComposer
        question={question}
        pending={state.kind === "pending"}
        scope={scope}
        onScopeChange={setScope}
        onQuestionChange={setQuestion}
        onSubmit={() => void coordinator.submit(question, scope)}
        onCancel={() => { coordinator.cancel(); }}
      />

      {state.kind === "idle" && (
        <section className="rounded-xl border border-dashed px-6 py-12 text-center sm:py-16">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-muted">
            <BrainCircuit
              aria-hidden="true"
              className="size-6 text-muted-foreground"
            />
          </div>

          <h2 className="mt-4 font-semibold">
            Explore your knowledge base
          </h2>

          <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-muted-foreground">
            Submit a question to retrieve relevant evidence
            and generate an answer supported by your documents.
          </p>
        </section>
      )}

      {state.kind === "pending" && (
        <section className="min-w-0 space-y-4 rounded-xl border bg-card p-5">
          <h2 className="font-medium">
            {state.phase === "verifying_scope"
              ? "Checking selected documents"
              : "Preparing your answer"}
          </h2>

          <p className="text-xs text-muted-foreground" role="status">
            {getQuestionScopeLabel(state.scope)}
          </p>

          <p className="whitespace-pre-wrap text-sm text-muted-foreground [overflow-wrap:anywhere]">
            {state.question}
          </p>

          <div
            aria-hidden="true"
            className="space-y-3"
          >
            <div className="h-4 w-full animate-pulse rounded bg-muted motion-reduce:animate-none" />
            <div className="h-4 w-5/6 animate-pulse rounded bg-muted motion-reduce:animate-none" />
            <div className="h-4 w-2/3 animate-pulse rounded bg-muted motion-reduce:animate-none" />
          </div>
        </section>
      )}

      {state.kind === "cancelled" && (
        <section
          role="status"
          className="flex min-w-0 items-start gap-3 rounded-xl border bg-card p-5"
        >
          <Info
            aria-hidden="true"
            className="mt-0.5 size-5 shrink-0 text-muted-foreground"
          />

          <div className="min-w-0 space-y-1">
            <h2 className="font-medium">
              Stopped waiting for an answer
            </h2>

            <p className="text-sm leading-6 text-muted-foreground">
              Your question is still available above.
              The server may continue processing the
              previous request.
            </p>
          </div>
        </section>
      )}

      {state.kind === "error" && (
        <section
          role="alert"
          className="flex min-w-0 items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-5"
        >
          <AlertCircle
            aria-hidden="true"
            className="mt-0.5 size-5 shrink-0 text-destructive"
          />

          <div className="min-w-0 space-y-2">
            <h2 className="font-medium text-destructive">
              Unable to answer your question
            </h2>

            <p className="text-sm leading-6 [overflow-wrap:anywhere]">
              {state.message}
            </p>

            <p className="text-sm text-muted-foreground">
              {state.failureKind === "scope"
                ? "Review your selected documents before submitting again."
                : "Review your question and submit it again when you are ready."}
            </p>

            {state.correlationId && (
              <p className="text-xs text-muted-foreground [overflow-wrap:anywhere]">
                Request ID: {state.correlationId}
              </p>
            )}
          </div>
        </section>
      )}

      {state.kind === "success" && (
        <AssistantResponse
          question={state.question}
          response={state.response}
          scope={state.scope}
        />
      )}
    </div>
  );
}
