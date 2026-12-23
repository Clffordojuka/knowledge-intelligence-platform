import {
  MAX_QUESTION_LENGTH,
} from "../api/contracts/questions.ts";

export function getQuestionDraftState(question: string) {
  const characterCount = Array.from(question.trim()).length;

  const exceedsLimit =
    characterCount > MAX_QUESTION_LENGTH;

  return {
    characterCount,
    exceedsLimit,
    canSubmit: characterCount > 0 && !exceedsLimit,
  };
}
