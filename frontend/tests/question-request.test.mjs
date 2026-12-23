import assert from "node:assert/strict";
import test from "node:test";

import { ApiError } from "../src/lib/api/client.ts";

import {
  ScopeEligibilityError,
} from "../src/lib/assistant/question-scope.ts";

import {
  createQuestionRequestCoordinator,
} from "../src/lib/assistant/question-request.ts";

const DOCUMENT_ID = "28ffd589-2c16-4a0c-b4da-bcabdf7e2090";

const all = { kind: "all" };

function selectedScope() {
  return {
    kind: "selected",
    documents: [{
      id: DOCUMENT_ID,
      filename: "credit_policy.txt",
    }],
  };
}

const answer = {
  question: "Question",
  answer: "Grounded answer.",
  status: "answered",
  citations: [],
};

function deferred() {
  let resolve;
  let reject;

  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });

  return { promise, resolve, reject };
}

function harness(overrides = {}) {
  const states = [];

  const coordinator =
    createQuestionRequestCoordinator(
      (state) => states.push(state),
      {
        verifyScope: async () => {},
        ask: async () => answer,
        ...overrides,
      },
    );

  return {
    states,
    coordinator,
    latest: () => states.at(-1),
  };
}

test("rejects invalid submissions before making requests", async () => {
  let calls = 0;

  const { coordinator, states } = harness({
    verifyScope: async () => {
      calls += 1;
    },
    ask: async () => {
      calls += 1;
      return answer;
    },
  });

  assert.equal(
    await coordinator.submit("   ", all),
    false,
  );

  assert.equal(
    await coordinator.submit("Question", {
      kind: "selected",
      documents: [],
    }),
    false,
  );

  assert.equal(calls, 0);
  assert.deepEqual(states, []);
});

test("completes an unrestricted question request", async () => {
  const { coordinator, states, latest } = harness();

  assert.equal(
    await coordinator.submit("  Question  ", all),
    true,
  );

  assert.deepEqual(
    states.map((state) => state.kind),
    ["pending", "success"],
  );

  assert.equal(latest().question, "Question");
  assert.deepEqual(latest().scope, all);
});

test("verifies selected scope before requesting generation", async () => {
  const events = [];

  const { coordinator, states } = harness({
    verifyScope: async (scope) => {
      events.push("verify");
      assert.deepEqual(scope, selectedScope());
    },
    ask: async (request) => {
      events.push("ask");

      assert.deepEqual(request, {
        question: "Question",
        document_id: DOCUMENT_ID,
      });

      return answer;
    },
  });

  await coordinator.submit("Question", selectedScope());

  assert.deepEqual(events, ["verify", "ask"]);

  assert.deepEqual(
    states.slice(0, 2).map((state) => state.phase),
    ["verifying_scope", "answering"],
  );
});

test("preserves submitted scope independently of later changes", async () => {
  const scope = selectedScope();
  const verification = deferred();

  const { coordinator, latest } = harness({
    verifyScope: () => verification.promise,
  });

  const pending = coordinator.submit(
    "Question",
    scope,
  );

  scope.documents[0].filename = "changed.txt";
  scope.documents.length = 0;

  verification.resolve();

  await pending;

  assert.deepEqual(
    latest().scope,
    selectedScope(),
  );
});

test("treats insufficient evidence as a successful API result", async () => {
  const insufficient = {
    ...answer,
    status: "insufficient_evidence",
    answer: "The evidence is insufficient.",
  };

  const { coordinator, latest } = harness({
    ask: async () => insufficient,
  });

  await coordinator.submit("Question", all);

  assert.equal(latest().kind, "success");

  assert.equal(
    latest().response.status,
    "insufficient_evidence",
  );
});

test("prevents duplicate concurrent submissions", async () => {
  const request = deferred();
  const started = deferred();

  let calls = 0;

  const { coordinator } = harness({
    ask: async () => {
      calls += 1;
      started.resolve();

      return request.promise;
    },
  });

  const first = coordinator.submit("Question", all);

  await started.promise;

  assert.equal(
    await coordinator.submit("Another question", all),
    false,
  );

  request.resolve(answer);

  await first;

  assert.equal(calls, 1);
});

test("prevents generation when selected scope becomes ineligible", async () => {
  let askCalls = 0;

  const { coordinator, latest } = harness({
    verifyScope: async () => {
      throw new ScopeEligibilityError(
        "Selected document is not ready.",
      );
    },
    ask: async () => {
      askCalls += 1;
      return answer;
    },
  });

  await coordinator.submit(
    "Question",
    selectedScope(),
  );

  assert.equal(latest().kind, "error");
  assert.equal(latest().failureKind, "scope");
  assert.equal(askCalls, 0);
});

test("preserves HTTP status and correlation IDs on failure", async () => {
  const { coordinator, latest } = harness({
    ask: async () => {
      throw new ApiError("Service unavailable.", {
        kind: "http",
        status: 503,
        correlationId: "question-failure-001",
      });
    },
  });

  await coordinator.submit("Question", all);

  assert.equal(latest().kind, "error");
  assert.equal(latest().status, 503);

  assert.equal(
    latest().correlationId,
    "question-failure-001",
  );
});

test("does not automatically resubmit failed requests", async () => {
  let calls = 0;

  const { coordinator, latest } = harness({
    ask: async () => {
      calls += 1;

      throw new ApiError("Network failure.", {
        kind: "network",
      });
    },
  });

  await coordinator.submit("Question", all);

  assert.equal(calls, 1);
  assert.equal(latest().failureKind, "network");
});

test("allows explicit resubmission after failure", async () => {
  let calls = 0;

  const { coordinator, latest } = harness({
    ask: async () => {
      calls += 1;

      if (calls === 1) {
        throw new ApiError("Temporary failure.", {
          kind: "http",
          status: 502,
        });
      }

      return answer;
    },
  });

  await coordinator.submit("Question", all);

  assert.equal(latest().kind, "error");

  await coordinator.submit("Question", all);

  assert.equal(latest().kind, "success");
  assert.equal(calls, 2);
});

test("cancels scope verification before generation begins", async () => {
  const verification = deferred();

  let askCalls = 0;
  let capturedSignal;

  const { coordinator, latest } = harness({
    verifyScope: (_scope, signal) => {
      capturedSignal = signal;
      return verification.promise;
    },
    ask: async () => {
      askCalls += 1;
      return answer;
    },
  });

  const pending = coordinator.submit(
    "Question",
    selectedScope(),
  );

  assert.equal(coordinator.cancel(), true);

  assert.equal(capturedSignal.aborted, true);

  verification.resolve();

  await pending;

  assert.equal(latest().kind, "cancelled");
  assert.equal(askCalls, 0);
});

test("ignores late responses from a cancelled request", async () => {
  const oldRequest = deferred();
  const started = deferred();

  let calls = 0;

  const { coordinator, latest } = harness({
    ask: async () => {
      calls += 1;

      if (calls === 1) {
        started.resolve();
        return oldRequest.promise;
      }

      return {
        ...answer,
        answer: "New answer.",
      };
    },
  });

  const first = coordinator.submit(
    "Old question",
    all,
  );

  await started.promise;

  coordinator.cancel();

  await coordinator.submit("New question", all);

  oldRequest.resolve({
    ...answer,
    answer: "Old answer.",
  });

  await first;

  assert.equal(latest().kind, "success");
  assert.equal(latest().question, "New question");
  assert.equal(latest().response.answer, "New answer.");
});

test("supports silent cancellation during workspace unmount", async () => {
  const request = deferred();
  const started = deferred();

  const { coordinator, states } = harness({
    ask: async () => {
      started.resolve();
      return request.promise;
    },
  });

  const pending = coordinator.submit("Question", all);

  await started.promise;

  const stateCount = states.length;

  coordinator.cancel({ notify: false });

  request.resolve(answer);

  await pending;

  assert.equal(states.length, stateCount);
});

test("preserves transport-level cancellation", async () => {
  const { coordinator, latest } = harness({
    ask: async () => {
      throw new DOMException(
        "Request aborted.",
        "AbortError",
      );
    },
  });

  await coordinator.submit("Question", all);

  assert.equal(latest().kind, "cancelled");
});
