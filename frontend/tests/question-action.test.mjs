import test from "node:test";
import assert from "node:assert/strict";

import {
  createQuestionActionGate,
  QUESTION_ACTION_GUARD_MS,
} from "../src/lib/assistant/question-action.ts";

function fixture() {
  let time = 0;

  return {
    resolve: createQuestionActionGate(() => time),
    advance(ms) {
      time += ms;
    },
  };
}

const ready = {
  pending: false,
  canSubmit: true,
  clickCount: 1,
};

const pending = {
  ...ready,
  pending: true,
};

test("allows a valid question submission", () => {
  const gate = fixture();

  assert.equal(gate.resolve(ready), "submit");
});

test("rejects invalid submissions without consuming the guard", () => {
  const gate = fixture();

  assert.equal(
    gate.resolve({ ...ready, canSubmit: false }),
    null,
  );

  assert.equal(gate.resolve(ready), "submit");
});

test("prevents accidental cancellation from a rapid second click", () => {
  const gate = fixture();

  assert.equal(gate.resolve(ready), "submit");

  gate.advance(100);

  assert.equal(gate.resolve(pending), null);
});

test("allows deliberate cancellation after the guard interval", () => {
  const gate = fixture();

  assert.equal(gate.resolve(ready), "submit");

  gate.advance(QUESTION_ACTION_GUARD_MS);

  assert.equal(gate.resolve(pending), "cancel");
});

test("prevents rapid resubmission after cancellation", () => {
  const gate = fixture();

  assert.equal(gate.resolve(ready), "submit");

  gate.advance(1000);

  assert.equal(gate.resolve(pending), "cancel");

  gate.advance(100);

  assert.equal(gate.resolve(ready), null);

  gate.advance(QUESTION_ACTION_GUARD_MS);

  assert.equal(gate.resolve(ready), "submit");
});

test("ignores browser-recognized multi-click gestures", () => {
  const gate = fixture();

  assert.equal(gate.resolve(ready), "submit");

  gate.advance(1000);

  assert.equal(
    gate.resolve({ ...pending, clickCount: 2 }),
    null,
  );

  assert.equal(gate.resolve(pending), "cancel");
});

test("supports keyboard activation with zero click count", () => {
  const gate = fixture();

  assert.equal(
    gate.resolve({ ...ready, clickCount: 0 }),
    "submit",
  );
});
