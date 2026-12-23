import { useId, useState } from "react";

import {
  createQuestionActionGate,
} from "@/lib/assistant/question-action";

import {
  ArrowUp,
  LoaderCircle,
  Square,
} from "lucide-react";

import { Button } from "@/components/ui/button";

import {
  isValidQuestionScope,
  type QuestionScope,
} from "@/lib/assistant/question-scope";

import {
  QuestionScopeSelector,
} from "./question-scope-selector";

import {
  MAX_QUESTION_LENGTH,
} from "@/lib/api/contracts/questions";

import {
  getQuestionDraftState,
} from "@/lib/assistant/question-draft";

type QuestionComposerProps = {
  question: string;
  pending: boolean;
  scope: QuestionScope;
  onScopeChange: (scope: QuestionScope) => void;
  onQuestionChange: (question: string) => void;
  onSubmit: () => void;
  onCancel: () => void;
};

export function QuestionComposer({
  question,
  pending,
  scope,
  onScopeChange,
  onQuestionChange,
  onSubmit,
  onCancel,
}: QuestionComposerProps) {
  const questionId = useId();
  const helpId = useId();
  const counterId = useId();

  const [resolveAction] = useState(
    () => createQuestionActionGate(),
  );

  const {
    characterCount,
    exceedsLimit,
    canSubmit,
  } = getQuestionDraftState(question);

  const canAsk =
    canSubmit && isValidQuestionScope(scope);

  return (
    <form
      aria-label="Ask a question"
      className="min-w-0 space-y-4 rounded-xl border bg-card p-4 text-card-foreground shadow-sm sm:p-6"
      onSubmit={(event) => {
        event.preventDefault();

        if (
          !pending &&
          resolveAction({
            pending: false,
            canSubmit: canAsk,
            clickCount: 0,
          }) === "submit"
        ) {
          onSubmit();
        }
      }}
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label
          htmlFor={questionId}
          className="font-semibold"
        >
          Your question
        </label>

        <QuestionScopeSelector
          scope={scope}
          disabled={pending}
          onScopeChange={onScopeChange}
        />
      </div>

      <textarea
        id={questionId}
        value={question}
        rows={4}
        readOnly={pending}
        aria-invalid={exceedsLimit || undefined}
        aria-describedby={`${helpId} ${counterId}`}
        placeholder="Ask a question about your documents..."
        onChange={(event) =>
          onQuestionChange(event.target.value)
        }
        className="block min-h-32 w-full min-w-0 resize-y rounded-lg border border-input bg-background px-3 py-3 text-base leading-6 shadow-xs outline-none transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive sm:text-sm"
      />

      <div
        id={helpId}
        className="text-xs leading-5 text-muted-foreground"
      >
        Each question is answered independently using
        available knowledge sources.
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <span
          id={counterId}
          className={
            exceedsLimit
              ? "text-xs font-medium text-destructive"
              : "text-xs tabular-nums text-muted-foreground"
          }
        >
          {characterCount.toLocaleString("en-US")}
          {" / "}
          {MAX_QUESTION_LENGTH.toLocaleString("en-US")}
          {" characters"}
        </span>

        <Button
          type="button"
          variant={pending ? "outline" : "default"}
          size="lg"
          className="min-h-11 min-w-36"
          disabled={!pending && !canAsk}
          onClick={(event) => {
            event.preventDefault();

            const action = resolveAction({
              pending,
              canSubmit: canAsk,
              clickCount: event.detail,
            });

            if (action === "cancel") {
              onCancel();
            } else if (action === "submit") {
              onSubmit();
            }
          }}
        >
          {pending ? (
            <>
              <Square aria-hidden="true" className="size-3" />
              Stop waiting
            </>
          ) : (
            <>
              <ArrowUp aria-hidden="true" />
              Ask question
            </>
          )}
        </Button>
      </div>

      {exceedsLimit && (
        <p
          role="alert"
          className="text-sm text-destructive"
        >
          Your question exceeds the maximum length.
          Please shorten it before submitting.
        </p>
      )}

      {pending && (
        <p
          role="status"
          className="flex items-center gap-2 text-sm text-muted-foreground"
        >
          <LoaderCircle
            aria-hidden="true"
            className="size-4 animate-spin motion-reduce:animate-none"
          />
          Checking sources and preparing an answer...
        </p>
      )}
    </form>
  );
}
