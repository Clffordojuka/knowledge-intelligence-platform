import { isDeepStrictEqual } from "node:util";
import {
  expect,
  test as base,
  type Page,
  type Route,
} from "@playwright/test";
import type {
  DocumentDetailResponse,
  DocumentListResponse,
  DocumentResponse,
} from "../../src/lib/api/contracts/documents";
import type {
  Citation,
  QuestionAnswerResponse,
  QuestionRequest,
} from "../../src/lib/api/contracts/questions";

const documentsPath = "/api/kip/documents";
const questionsPath = "/api/kip/questions/ask";
const requestId = "kip-assistant-browser-acceptance";

type QuestionPlan = {
  request: QuestionRequest;
  status: number;
  body: unknown;
  held?: boolean;
  allowAbortedResponse?: boolean;
};

type PlanControl = {
  release: () => void;
  finished: Promise<void>;
};

type PendingPlan = QuestionPlan & {
  released: Promise<void>;
  control: PlanControl;
  finish: () => void;
};

type AssistantGateway = {
  requests: string[];
  questionRequests: unknown[];
  seed: (documents: DocumentDetailResponse[]) => void;
  setIndexingStatus: (
    id: string,
    status: DocumentResponse["indexing_status"],
  ) => void;
  setListUnavailable: (unavailable: boolean) => void;
  planQuestion: (plan: QuestionPlan) => PlanControl;
};

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => { resolve = () => done(); });
  return { promise, resolve };
}

function document(
  number: number,
  overrides: Partial<DocumentDetailResponse> = {},
): DocumentDetailResponse {
  return {
    id: `a1520000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    filename: `browser-policy-${String(number).padStart(2, "0")}.pdf`,
    content_type: "application/pdf",
    file_size_bytes: 2048,
    status: "completed",
    indexing_status: "completed",
    created_at: "2026-12-20T10:00:00Z",
    updated_at: "2026-12-20T10:05:00Z",
    chunk_count: 3,
    page_count: 5,
    extracted_char_count: 1024,
    ...overrides,
  };
}

function summary(item: DocumentDetailResponse): DocumentResponse {
  return {
    id: item.id,
    filename: item.filename,
    content_type: item.content_type,
    file_size_bytes: item.file_size_bytes,
    status: item.status,
    indexing_status: item.indexing_status,
    created_at: item.created_at,
    chunk_count: item.chunk_count,
  };
}

function citation(item: DocumentResponse, index: number): Citation {
  return {
    citation_id: `C${index}`,
    document_id: item.id,
    filename: item.filename,
    section_title: "Synthetic archive transfer policy",
    page_start: 2,
    page_end: 3,
    chunk_ids: [`a1530000-0000-4000-8000-${item.id.slice(-12)}`],
    evidence: `Synthetic supporting evidence from ${item.filename}.`,
  };
}

function grounded(
  question: string,
  sources: DocumentResponse[],
  answer = "The synthetic archive transfer requires approval. [C1]",
): QuestionAnswerResponse {
  return {
    question,
    answer,
    status: "answered",
    citations: sources.map((source, index) => citation(source, index + 1)),
  };
}

async function respond(route: Route, status: number, body: unknown) {
  await route.fulfill({
    status,
    contentType: "application/json",
    headers: { "X-Correlation-ID": requestId },
    body: JSON.stringify(body),
  });
}

// Fail closed: only scoped document lookups and explicitly planned question
// requests are fulfilled. No request reaches the development API or an LLM.
const test = base.extend<{ gateway: AssistantGateway }>({
  gateway: [
    async ({ context }, provideFixture) => {
      let documents: DocumentDetailResponse[] = [];
      let listUnavailable = false;
      const plans: PendingPlan[] = [];
      const started: PendingPlan[] = [];
      const requests: string[] = [];
      const questionRequests: unknown[] = [];
      const unexpected: string[] = [];

      await context.route("**/api/kip/**", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        const signature = `${request.method()} ${url.pathname}${url.search}`;
        requests.push(signature);

        async function reject(reason: string) {
          unexpected.push(`${signature}: ${reason}`);
          await route.abort("blockedbyclient");
        }

        if (request.method() === "GET" && url.pathname === documentsPath) {
          const limit = Number(url.searchParams.get("limit"));
          const offset = Number(url.searchParams.get("offset"));

          if (
            limit !== 10 ||
            !url.searchParams.has("offset") ||
            !Number.isSafeInteger(offset) ||
            offset < 0 ||
            Array.from(url.searchParams.keys()).length !== 2
          ) {
            await reject("Unexpected scope pagination parameters");
            return;
          }

          if (listUnavailable) {
            await respond(route, 503, { detail: "Test library unavailable" });
            return;
          }

          const response: DocumentListResponse = {
            items: documents.slice(offset, offset + limit).map(summary),
            total: documents.length,
            limit,
            offset,
          };
          await respond(route, 200, response);
          return;
        }

        const item = documents.find(
          (doc) => url.pathname === `${documentsPath}/${doc.id}`,
        );

        if (request.method() === "GET" && item && !url.search) {
          await respond(route, 200, item);
          return;
        }

        if (
          request.method() === "POST" &&
          url.pathname === questionsPath &&
          !url.search
        ) {
          let body: unknown;
          try {
            body = request.postDataJSON();
          } catch {
            await reject("Invalid JSON request");
            return;
          }
          questionRequests.push(body);

          const plan = plans.shift();

          if (!plan) {
            await reject("Unplanned question submission");
            return;
          }

          started.push(plan);

          try {
            if (
              !(request.headers()["content-type"] ?? "").includes("application/json") ||
              !isDeepStrictEqual(body, plan.request)
            ) {
              await reject("Question request did not match the expected scope or text");
              return;
            }

            await plan.released;

            try {
              await respond(route, plan.status, plan.body);
            } catch (error) {
              // An explicitly cancelled browser request may no longer accept
              // a response. Other route failures remain test errors.
              if (!plan.allowAbortedResponse) {
                unexpected.push(`Failed to fulfill ${signature}: ${String(error)}`);
              }
            }
          } finally {
            plan.finish();
          }
          return;
        }

        await reject("Unexpected assistant gateway request");
      });

      try {
        await provideFixture({
          requests,
          questionRequests,
          seed(items) {
            documents = items.map((item) => ({ ...item }));
          },
          setIndexingStatus(id, status) {
            const item = documents.find((doc) => doc.id === id);
            if (!item) throw new Error("Unknown synthetic document");
            item.indexing_status = status;
          },
          setListUnavailable(unavailable) {
            listUnavailable = unavailable;
          },
          planQuestion(plan) {
            const release = deferred();
            const finished = deferred();
            const control: PlanControl = {
              release: release.resolve,
              finished: finished.promise,
            };
            plans.push({
              ...plan,
              released: release.promise,
              control,
              finish: finished.resolve,
            });
            if (!plan.held) control.release();
            return control;
          },
        });
      } finally {
        // Guarantee teardown cannot leave a test-held response blocked.
        for (const plan of [...plans, ...started]) {
          plan.control.release();
        }
        await Promise.all(started.map((plan) => plan.control.finished));
        expect(unexpected, "Unexpected application gateway requests").toEqual([]);
        expect(plans, "Unconsumed expected question requests").toHaveLength(0);
      }
    },
    { auto: true },
  ],
});

function composer(page: Page) {
  return page.getByRole("form", { name: "Ask a question", exact: true });
}

function draft(page: Page) {
  return composer(page).getByRole("textbox", { name: "Your question", exact: true });
}

function askButton(page: Page) {
  return composer(page).getByRole("button", { name: "Ask question", exact: true });
}

function result(page: Page) {
  return page.getByRole("region", { name: "Question result", exact: true });
}

function resultError(page: Page) {
  return page.getByRole("alert").filter({
    has: page.getByRole("heading", {
      name: "Unable to answer your question",
      exact: true,
    }),
  });
}

async function submit(page: Page, question: string) {
  await draft(page).fill(question);
  await expect(askButton(page)).toBeEnabled();
  await askButton(page).click();
}

async function openScope(page: Page, label = "All knowledge sources") {
  await composer(page).getByRole("button", { name: label, exact: true }).click();
  const sheet = page.getByRole("dialog", { name: "Knowledge scope", exact: true });
  await expect(sheet).toBeVisible();
  return sheet;
}

async function selectScopeMode(page: Page) {
  const sheet = await openScope(page);
  await sheet.getByRole("radio", { name: /^Selected documents/ }).check();
  return sheet;
}

async function chooseSingle(page: Page, item: DocumentResponse) {
  const sheet = await selectScopeMode(page);
  const checkbox = sheet.getByRole("checkbox", { name: item.filename });
  await expect(checkbox).toBeEnabled();
  await checkbox.check();
  await sheet.getByRole("button", { name: "Apply scope", exact: true }).click();
  await expect(sheet).toBeHidden();
  await expect(composer(page).getByRole("button", {
    name: "1 document selected",
    exact: true,
  })).toBeVisible();
}

function expectVerifiedBeforeAsk(gateway: AssistantGateway, ids: string[]) {
  const postIndex = gateway.requests.indexOf(`POST ${questionsPath}`);
  expect(postIndex).toBeGreaterThanOrEqual(0);

  for (const id of ids) {
    const detailIndex = gateway.requests.indexOf(`GET ${documentsPath}/${id}`);
    expect(detailIndex).toBeGreaterThanOrEqual(0);
    expect(detailIndex).toBeLessThan(postIndex);
  }
}

async function waitForActionGuard(page: Page) {
  // The production question-action gate rejects transitions within 500 ms.
  // This wait is for that deliberate UI guard, not a network or rendering wait.
  await page.waitForTimeout(550);
}

test.beforeEach(async ({ page }) => {
  const response = await page.goto("/assistant");
  expect(response?.status()).toBe(200);
  await expect(composer(page)).toBeVisible();
  await expect(page.getByRole("heading", {
    name: "Explore your knowledge base",
  })).toBeVisible();
});

test("question validation blocks blank and over-length drafts without sending a request", async ({
  page,
  gateway,
}) => {
  await expect(askButton(page)).toBeDisabled();

  await draft(page).fill("   ");
  await expect(askButton(page)).toBeDisabled();

  await draft(page).fill("x".repeat(4001));
  await expect(draft(page)).toHaveAttribute("aria-invalid", "true");
  await expect(composer(page).getByRole("alert")).toContainText(
    "Your question exceeds the maximum length.",
  );
  await expect(askButton(page)).toBeDisabled();

  await draft(page).fill("x".repeat(4000));
  await expect(askButton(page)).toBeEnabled();
  await expect(composer(page).getByRole("alert")).toHaveCount(0);
  expect(gateway.requests).toEqual([]);
});

test("unrestricted answers present grounded citations and the correct evidence provenance", async ({
  page,
  gateway,
}) => {
  const first = document(1);
  const second = document(2);
  const question = "What is the synthetic archive transfer requirement?";
  const response = grounded(
    question,
    [first, second],
    "# Archive transfer rule\n\nEvery transfer requires approval. [C1]\n\nThe transfer is recorded. [C2]\n\nUnknown reference [C99] remains literal.",
  );

  gateway.planQuestion({ request: { question }, status: 200, body: response });
  await submit(page, `  ${question}  `);

  const answer = result(page);
  await expect(answer.getByText("Answered", { exact: true })).toBeVisible();
  await expect(answer.getByText(question, { exact: true })).toBeVisible();
  await expect(answer.getByText("All knowledge sources", { exact: true }))
    .toBeVisible();
  await expect(answer.getByRole("heading", { name: "Archive transfer rule" }))
    .toBeVisible();
  await expect(answer.getByRole("heading", { name: "Supporting sources" }))
    .toBeVisible();

  const inlineAndChip = answer.getByRole("button", {
    name: "Inspect citation C1",
    exact: true,
  });
  await expect(inlineAndChip).toHaveCount(2);
  await expect(answer.getByText("Unknown reference [C99] remains literal.", {
    exact: true,
  })).toBeVisible();
  await expect(answer.getByRole("button", { name: "Inspect citation C99" }))
    .toHaveCount(0);

  const inline = inlineAndChip.first();
  await inline.click();
  const evidence = page.getByRole("dialog", {
    name: "Citation evidence",
    exact: true,
  });
  await expect(evidence.getByRole("heading", { name: first.filename })).toBeVisible();
  await expect(evidence.getByText(response.citations[0].evidence, { exact: true }))
    .toBeVisible();
  await expect(evidence.getByText("Synthetic archive transfer policy", {
    exact: true,
  })).toBeVisible();
  await expect(evidence.getByText("Pages 2-3", { exact: true })).toBeVisible();
  await expect(evidence.getByText(first.id, { exact: true })).toBeVisible();
  await expect(evidence.getByText(response.citations[0].chunk_ids[0], {
    exact: true,
  })).toBeVisible();

  await page.keyboard.press("Escape");
  await expect(evidence).toBeHidden();
  await expect(inline).toBeFocused();

  const secondSource = answer.getByRole("button", {
    name: `Inspect citation C2: ${second.filename}`,
    exact: true,
  });
  await secondSource.click();
  await expect(evidence.getByRole("heading", { name: second.filename }))
    .toBeVisible();
  await expect(evidence.getByText(response.citations[1].evidence, { exact: true }))
    .toBeVisible();
  await expect(evidence.getByText(response.citations[0].evidence, { exact: true }))
    .toHaveCount(0);
  await page.keyboard.press("Escape");
  await expect(evidence).toBeHidden();

  expect(gateway.requests).toEqual([`POST ${questionsPath}`]);
  expect(gateway.questionRequests).toEqual([{ question }]);
});

test("single-document scope excludes ineligible documents and verifies eligibility before generation", async ({
  page,
  gateway,
}) => {
  const ready = document(1);
  const failed = document(2, { indexing_status: "failed" });
  const processing = document(3, { status: "processing" });
  const empty = document(4, { chunk_count: 0 });
  gateway.seed([ready, failed, processing, empty]);

  const sheet = await selectScopeMode(page);
  const apply = sheet.getByRole("button", { name: "Apply scope" });
  await expect(apply).toBeDisabled();

  for (const item of [failed, processing, empty]) {
    await expect(sheet.getByRole("checkbox", { name: item.filename })).toBeDisabled();
  }

  const readyCheckbox = sheet.getByRole("checkbox", { name: ready.filename });
  await expect(readyCheckbox).toBeEnabled();
  await readyCheckbox.check();
  await expect(apply).toBeEnabled();
  await apply.click();
  await expect(sheet).toBeHidden();

  const question = "What is the rule in the selected policy?";
  const request = { question, document_id: ready.id };
  gateway.planQuestion({ request, status: 200, body: grounded(question, [ready]) });
  await submit(page, question);

  await expect(result(page).getByText("1 document selected", {
    exact: true,
  })).toBeVisible();
  await expect(result(page).getByRole("article").getByText(ready.filename, {
    exact: true,
  })).toBeVisible();
  expectVerifiedBeforeAsk(gateway, [ready.id]);
  expect(gateway.questionRequests).toEqual([request]);
  expect(gateway.requests).not.toContain(`GET ${documentsPath}/${failed.id}`);
});

test("multiple-document selection survives pagination and preserves the submitted identifiers", async ({
  page,
  gateway,
}) => {
  const items = Array.from({ length: 12 }, (_, index) => document(index + 1));
  gateway.seed(items);

  const sheet = await selectScopeMode(page);
  await sheet.getByRole("checkbox", { name: items[0].filename }).check();

  const pagination = sheet.getByRole("navigation", { name: "Document pagination" });
  await expect(pagination).toContainText("Showing 1-10 of 12 documents");
  await pagination.getByRole("button", { name: "Next", exact: true }).click();
  await expect(pagination).toContainText("Showing 11-12 of 12 documents");
  await sheet.getByRole("checkbox", { name: items[10].filename }).check();

  await expect(sheet.getByRole("heading", { name: "2 selected" })).toBeVisible();
  await sheet.getByText("Review selected documents", { exact: true }).click();
  await expect(sheet.getByRole("button", { name: `Remove ${items[0].filename}` }))
    .toBeVisible();
  await expect(sheet.getByRole("button", { name: `Remove ${items[10].filename}` }))
    .toBeVisible();
  await sheet.getByRole("button", { name: "Apply scope" }).click();
  await expect(sheet).toBeHidden();

  const question = "Compare the two selected synthetic policies.";
  const request = { question, document_ids: [items[0].id, items[10].id] };
  gateway.planQuestion({
    request,
    status: 200,
    body: grounded(question, [items[0], items[10]], "Both are synthetic policies. [C1, C2]"),
  });
  await submit(page, question);

  await expect(result(page).getByText("2 documents selected", { exact: true }))
    .toBeVisible();
  const article = result(page).getByRole("article");
  await expect(article.getByText(items[0].filename, { exact: true })).toBeVisible();
  await expect(article.getByText(items[10].filename, { exact: true })).toBeVisible();
  expectVerifiedBeforeAsk(gateway, request.document_ids);
  expect(gateway.questionRequests).toEqual([request]);
  expect(gateway.requests).toContain(`GET ${documentsPath}?limit=10&offset=10`);
});

test("cancelled scope edits preserve the applied filter and all-sources mode removes it", async ({
  page,
  gateway,
}) => {
  const item = document(1);
  gateway.seed([item]);
  await chooseSingle(page, item);

  let sheet = await openScope(page, "1 document selected");
  await sheet.getByRole("radio", { name: /^All knowledge sources/ }).check();
  await sheet.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(sheet).toBeHidden();
  await expect(composer(page).getByRole("button", { name: "1 document selected" }))
    .toBeVisible();

  sheet = await openScope(page, "1 document selected");
  await sheet.getByRole("radio", { name: /^All knowledge sources/ }).check();
  await sheet.getByRole("button", { name: "Apply scope" }).click();
  await expect(sheet).toBeHidden();

  const question = "Search all synthetic knowledge sources.";
  gateway.planQuestion({ request: { question }, status: 200, body: grounded(question, [item]) });
  await submit(page, question);
  await expect(result(page).getByText("All knowledge sources", { exact: true }))
    .toBeVisible();
  expect(gateway.questionRequests).toEqual([{ question }]);
  expect(gateway.requests).not.toContain(`GET ${documentsPath}/${item.id}`);
});

test("a document that becomes unindexed after selection blocks generation without widening scope", async ({
  page,
  gateway,
}) => {
  const item = document(1);
  gateway.seed([item]);
  await chooseSingle(page, item);
  gateway.setIndexingStatus(item.id, "failed");

  const question = "Can the selected document answer this?";
  await submit(page, question);
  const alert = resultError(page);
  await expect(alert).toContainText("A selected document is no longer ready for retrieval.");
  await expect(alert).toContainText("Review your selected documents before submitting again.");
  await expect(result(page)).toHaveCount(0);
  await expect(draft(page)).toHaveValue(question);
  expect(gateway.requests).toContain(`GET ${documentsPath}/${item.id}`);
  expect(gateway.questionRequests).toEqual([]);
});

test("citations outside the requested scope are rejected instead of displayed", async ({
  page,
  gateway,
}) => {
  const selected = document(1);
  const excluded = document(2);
  gateway.seed([selected, excluded]);
  await chooseSingle(page, selected);

  const question = "Use only the selected synthetic policy.";
  const request = { question, document_id: selected.id };
  gateway.planQuestion({
    request,
    status: 200,
    body: grounded(question, [excluded], "This out-of-scope response must not be rendered. [C1]"),
  });
  await submit(page, question);

  await expect(resultError(page)).toBeVisible();
  await expect(result(page)).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Inspect citation/ })).toHaveCount(0);
  await expect(draft(page)).toHaveValue(question);
  expectVerifiedBeforeAsk(gateway, [selected.id]);
  expect(gateway.questionRequests).toEqual([request]);
});

test("insufficient evidence is a valid abstention without fabricated citations", async ({
  page,
  gateway,
}) => {
  const question = "What is the unavailable synthetic policy?";
  const answer = "The available evidence is insufficient to answer this question.";

  gateway.planQuestion({
    request: { question },
    status: 200,
    body: { question, answer, status: "insufficient_evidence", citations: [] },
  });
  await submit(page, question);

  const observed = result(page);
  await expect(observed.getByText("Insufficient evidence", { exact: true }))
    .toBeVisible();
  await expect(observed.getByText(answer, { exact: true })).toBeVisible();
  await expect(observed.getByRole("heading", { name: "Supporting sources" }))
    .toHaveCount(0);
  await expect(observed.getByRole("button", { name: /^Inspect citation/ }))
    .toHaveCount(0);
  await expect(resultError(page)).toHaveCount(0);
  expect(gateway.questionRequests).toEqual([{ question }]);
});

test("provider unavailability preserves the draft and permits an explicit successful retry", async ({
  page,
  gateway,
}) => {
  const question = "Retry this synthetic question.";
  const request = { question };
  gateway.planQuestion({
    request,
    status: 503,
    body: { detail: "Synthetic provider unavailable" },
  });
  gateway.planQuestion({
    request,
    status: 200,
    body: grounded(question, [document(1)]),
  });

  await submit(page, question);
  await expect(resultError(page)).toContainText(`Request ID: ${requestId}`);
  await expect(result(page)).toHaveCount(0);
  await expect(draft(page)).toHaveValue(question);
  await expect(draft(page)).toBeEditable();

  await waitForActionGuard(page);
  await askButton(page).click();
  await expect(result(page).getByText("Answered", { exact: true })).toBeVisible();
  await expect(resultError(page)).toHaveCount(0);
  expect(gateway.questionRequests).toEqual([request, request]);
});

test("an answered response without evidence is rejected as an invalid contract", async ({
  page,
  gateway,
}) => {
  const question = "Should the unsupported answer be displayed?";
  const unsupported = "Unsupported synthetic answer.";
  gateway.planQuestion({
    request: { question },
    status: 200,
    body: { question, answer: unsupported, status: "answered", citations: [] },
  });

  await submit(page, question);
  await expect(resultError(page)).toBeVisible();
  await expect(result(page)).toHaveCount(0);
  await expect(page.getByText(unsupported, { exact: true })).toHaveCount(0);
  expect(gateway.questionRequests).toEqual([{ question }]);
});

test("rapid double clicks produce one submission and keep the pending request active", async ({
  page,
  gateway,
}) => {
  const question = "Submit this synthetic question only once.";
  const request = { question };
  const held = gateway.planQuestion({
    request,
    status: 200,
    body: grounded(question, [document(1)]),
    held: true,
  });

  await draft(page).fill(question);
  await askButton(page).dblclick({ delay: 30 });

  try {
    await expect.poll(() => gateway.questionRequests.length).toBe(1);
    await expect(page.getByRole("heading", { name: "Preparing your answer" }))
      .toBeVisible();
    await expect(composer(page).getByRole("button", { name: "Stop waiting" }))
      .toBeVisible();
    await expect(draft(page)).not.toBeEditable();
    await expect(composer(page).getByRole("button", { name: "All knowledge sources" }))
      .toBeDisabled();
    await expect(page.getByRole("heading", { name: "Stopped waiting for an answer" }))
      .toHaveCount(0);
  } finally {
    held.release();
  }

  await expect(result(page).getByText("Answered", { exact: true })).toBeVisible();
  expect(gateway.questionRequests).toEqual([request]);
});

test("cancellation preserves the draft and an abandoned response cannot overwrite a new result", async ({
  page,
  gateway,
}) => {
  const previous = "Wait for this synthetic answer.";
  const next = "Submit a replacement synthetic question.";
  const previousAnswer = "The old synthetic response must not appear. [C1]";
  const nextAnswer = "The replacement answer is current. [C1]";
  const held = gateway.planQuestion({
    request: { question: previous },
    status: 200,
    body: grounded(previous, [document(1)], previousAnswer),
    held: true,
    allowAbortedResponse: true,
  });
  gateway.planQuestion({
    request: { question: next },
    status: 200,
    body: grounded(next, [document(2)], nextAnswer),
  });

  try {
    await submit(page, previous);
    await expect.poll(() => gateway.questionRequests.length).toBe(1);
    await expect(composer(page).getByRole("button", { name: "Stop waiting" }))
      .toBeVisible();

    await waitForActionGuard(page);
    await composer(page).getByRole("button", { name: "Stop waiting" }).click();
    await expect(page.getByRole("heading", { name: "Stopped waiting for an answer" }))
      .toBeVisible();
    await expect(draft(page)).toHaveValue(previous);
    await expect(draft(page)).toBeEditable();

    await waitForActionGuard(page);
    await submit(page, next);
    await expect(result(page).getByText(next, { exact: true })).toBeVisible();
    await expect(result(page).getByText("Answered", { exact: true })).toBeVisible();
  } finally {
    held.release();
  }

  await held.finished;
  await expect(result(page).getByText(next, { exact: true })).toBeVisible();
  await expect(result(page)).toContainText("The replacement answer is current.");
  await expect(result(page)).not.toContainText("The old synthetic response must not appear.");
  expect(gateway.questionRequests).toEqual([
    { question: previous },
    { question: next },
  ]);
});

test("scope-library failure is recoverable and cannot submit an empty selection", async ({
  page,
  gateway,
}) => {
  const item = document(1);
  gateway.seed([item]);
  gateway.setListUnavailable(true);
  const sheet = await selectScopeMode(page);

  const alert = sheet.getByRole("alert");
  await expect(alert).toContainText("Unable to load documents.", { timeout: 15000 });
  const apply = sheet.getByRole("button", { name: "Apply scope" });
  await expect(apply).toBeDisabled();

  gateway.setListUnavailable(false);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(sheet.getByRole("checkbox", { name: item.filename })).toBeEnabled();
  await expect(alert).toHaveCount(0);
  await expect(apply).toBeDisabled();
  await sheet.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(sheet).toBeHidden();
  expect(gateway.questionRequests).toEqual([]);
});
