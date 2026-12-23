import { ApiError } from "../api/client.ts";
import { askQuestion } from "../api/questions.ts";

import type {
  QuestionAnswerResponse,
} from "../api/contracts/questions";

import {
  getQuestionDraftState,
} from "./question-draft.ts";

import {
  buildScopedQuestionRequest,
  isValidQuestionScope,
  ScopeEligibilityError,
  verifyQuestionScope,
  type QuestionScope,
} from "./question-scope.ts";

export type QuestionSubmission = {
  question: string;
  scope: QuestionScope;
};

export type QuestionFailureKind =
  | "scope"
  | "http"
  | "network"
  | "invalid_response"
  | "unexpected";

export type QuestionFailure = {
  failureKind: QuestionFailureKind;
  message: string;
  status?: number;
  correlationId?: string;
};

export type QuestionRequestState =
  | { kind: "idle" }
  | (
      QuestionSubmission & {
        kind: "pending";
        phase: "verifying_scope" | "answering";
      }
    )
  | (
      QuestionSubmission & {
        kind: "success";
        response: QuestionAnswerResponse;
      }
    )
  | (
      QuestionSubmission & {
        kind: "error";
      } & QuestionFailure
    )
  | (
      QuestionSubmission & {
        kind: "cancelled";
      }
    );

type RequestServices = {
  verifyScope: typeof verifyQuestionScope;
  ask: typeof askQuestion;
};

type ActiveRequest = {
  submission: QuestionSubmission;
  controller: AbortController;
};

export function describeQuestionFailure(
  error: unknown,
): QuestionFailure {
  if (error instanceof ScopeEligibilityError) {
    return {
      failureKind: "scope",
      message: error.message,
    };
  }

  if (error instanceof ApiError) {
    return {
      failureKind: error.kind,
      message: error.message,
      status: error.status,
      correlationId: error.correlationId,
    };
  }

  return {
    failureKind: "unexpected",
    message:
      "The question could not be completed. Please try again.",
  };
}

function snapshotSubmission(
  question: string,
  scope: QuestionScope,
): QuestionSubmission {
  return {
    question: question.trim(),
    scope:
      scope.kind === "all"
        ? { kind: "all" }
        : {
            kind: "selected",
            documents: scope.documents.map(
              (document) => ({ ...document }),
            ),
          },
  };
}

/**
 * Coordinate independent question requests.
 *
 * A cancelled or superseded request must never update
 * the current workspace, even if its promise resolves later.
 */
export function createQuestionRequestCoordinator(
  onStateChange: (state: QuestionRequestState) => void,
  services: RequestServices = {
    verifyScope: verifyQuestionScope,
    ask: askQuestion,
  },
) {
  let activeRequest: ActiveRequest | null = null;

  async function submit(
    question: string,
    scope: QuestionScope,
  ): Promise<boolean> {
    if (
      activeRequest ||
      !getQuestionDraftState(question).canSubmit ||
      !isValidQuestionScope(scope)
    ) {
      return false;
    }

    const submission = snapshotSubmission(
      question,
      scope,
    );

    const request: ActiveRequest = {
      submission,
      controller: new AbortController(),
    };

    activeRequest = request;

    const signal = request.controller.signal;

    onStateChange({
      ...submission,
      kind: "pending",
      phase:
        submission.scope.kind === "selected"
          ? "verifying_scope"
          : "answering",
    });

    try {
      await services.verifyScope(
        submission.scope,
        signal,
      );

      if (
        activeRequest !== request ||
        signal.aborted
      ) {
        return true;
      }

      if (submission.scope.kind === "selected") {
        onStateChange({
          ...submission,
          kind: "pending",
          phase: "answering",
        });
      }

      const response = await services.ask(
        buildScopedQuestionRequest(
          submission.question,
          submission.scope,
        ),
        signal,
      );

      if (
        activeRequest !== request ||
        signal.aborted
      ) {
        return true;
      }

      onStateChange({
        ...submission,
        kind: "success",
        response,
      });
    } catch (error) {
      if (activeRequest !== request) {
        return true;
      }

      if (
        signal.aborted ||
        (
          error instanceof Error &&
          error.name === "AbortError"
        )
      ) {
        onStateChange({
          ...submission,
          kind: "cancelled",
        });
      } else {
        onStateChange({
          ...submission,
          ...describeQuestionFailure(error),
          kind: "error",
        });
      }
    } finally {
      if (activeRequest === request) {
        activeRequest = null;
      }
    }

    return true;
  }

  function cancel(
    options: { notify?: boolean } = {},
  ): boolean {
    const request = activeRequest;

    if (!request) {
      return false;
    }

    activeRequest = null;

    request.controller.abort();

    if (options.notify !== false) {
      onStateChange({
        ...request.submission,
        kind: "cancelled",
      });
    }

    return true;
  }

  return {
    submit,
    cancel,
  };
}
