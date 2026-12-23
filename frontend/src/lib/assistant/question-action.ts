export const QUESTION_ACTION_GUARD_MS = 500;

type QuestionActionInput = {
  pending: boolean;
  canSubmit: boolean;
  clickCount: number;
};

type QuestionAction = "submit" | "cancel" | null;

/**
 * Prevent accidental rapid transitions between request actions.
 */
export function createQuestionActionGate(
  clock: () => number = () => performance.now(),
) {
  let lastActionAt: number | null = null;

  return function resolveAction({
    pending,
    canSubmit,
    clickCount,
  }: QuestionActionInput): QuestionAction {
    if ((!pending && !canSubmit) || clickCount > 1) {
      return null;
    }

    const now = clock();

    if (
      lastActionAt !== null &&
      now - lastActionAt < QUESTION_ACTION_GUARD_MS
    ) {
      return null;
    }

    lastActionAt = now;

    return pending ? "cancel" : "submit";
  };
}
