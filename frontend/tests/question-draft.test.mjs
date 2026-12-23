import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_QUESTION_LENGTH,
} from "../src/lib/api/contracts/questions.ts";

import {
  getQuestionDraftState,
} from "../src/lib/assistant/question-draft.ts";

test("prevents submitting empty or whitespace-only questions", () => {
  for (const question of ["", "   ", "\n\t"]) {
    assert.deepEqual(
      getQuestionDraftState(question),
      {
        characterCount: 0,
        exceedsLimit: false,
        canSubmit: false,
      },
    );
  }
});

test("counts trimmed question characters", () => {
  assert.deepEqual(
    getQuestionDraftState("  Hello  "),
    {
      characterCount: 5,
      exceedsLimit: false,
      canSubmit: true,
    },
  );
});

test("allows the exact question length limit", () => {
  const state = getQuestionDraftState(
    "a".repeat(MAX_QUESTION_LENGTH),
  );

  assert.equal(state.canSubmit, true);
  assert.equal(state.exceedsLimit, false);
});

test("prevents submitting excessively long questions", () => {
  const state = getQuestionDraftState(
    "a".repeat(MAX_QUESTION_LENGTH + 1),
  );

  assert.equal(state.canSubmit, false);
  assert.equal(state.exceedsLimit, true);
});

test("counts Unicode characters consistently with the API", () => {
  const question =
    String.fromCodePoint(0x1f600).repeat(MAX_QUESTION_LENGTH);

  const state = getQuestionDraftState(question);

  assert.equal(
    state.characterCount,
    MAX_QUESTION_LENGTH,
  );

  assert.equal(state.canSubmit, true);
});

test("rejects Unicode questions exceeding the limit", () => {
  const question =
    String.fromCodePoint(0x1f600)
      .repeat(MAX_QUESTION_LENGTH + 1);

  const state = getQuestionDraftState(question);

  assert.equal(state.exceedsLimit, true);
  assert.equal(state.canSubmit, false);
});
