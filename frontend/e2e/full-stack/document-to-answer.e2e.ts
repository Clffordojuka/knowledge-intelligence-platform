import { expect, test, type Page, type Response } from "@playwright/test";
import type {
  DocumentDetailResponse,
  DocumentListResponse,
  DocumentResponse,
} from "../../src/lib/api/contracts/documents";
import type {
  QuestionAnswerResponse,
  QuestionRequest,
} from "../../src/lib/api/contracts/questions";

// Keep these synthetic inputs aligned with tests/system/test_document_to_answer.py.
const primaryFilename = "falcon_transfer_policy.txt";
const distractorFilename = "peregrine_transfer_policy.txt";
const primarySentence = "Every Falcon archive transfer requires approval code AMBER-741.";
const distractorSentence = "Every Peregrine archive transfer requires approval code VIOLET-902.";
const primaryContent = `1. Falcon archive transfers\n\n${primarySentence}\n`;
const distractorContent = `1. Peregrine archive transfers\n\n${distractorSentence}\n`;
const question = "What approval code must be used for a Falcon archive transfer?";
const abstention = "The supplied evidence does not establish the requested requirement.";
const runId = process.env.KIP_FULL_STACK_RUN_ID!;
const origin = process.env.KIP_FULL_STACK_FRONTEND_ORIGIN!;
const runHeader = "x-kip-full-stack-run-id";
const correlation = "x-correlation-id";
const gateway = "/api/kip";

function matches(response: Response, path: string, method: string) {
  const url = new URL(response.url());
  return url.origin === origin && url.pathname === gateway + path &&
    response.request().method() === method;
}

async function verifiedResponse(response: Response, status: number) {
  expect(response.status()).toBe(status);
  expect(await response.headerValue(runHeader)).toBe(runId);
  expect(await response.headerValue(correlation)).toBeTruthy();
}

test.beforeEach(async ({ request }) => {
  // Even if a local port is reused, never allow mutation of an unidentified
  // backend. No request mocking or route interception is used.
  expect(runId).toMatch(/^[0-9a-f]{16}$/);
  const identity = `kip-full-stack-${runId}`;
  const response = await request.get(gateway + "/health/ready", {
    headers: { "X-Correlation-ID": identity },
    timeout: 30_000,
    maxRedirects: 0,
  });
  expect(response.status()).toBe(200);
  expect(response.headers()[runHeader]).toBe(runId);
  expect(response.headers()[correlation]).toBe(identity);
  expect(await response.json()).toMatchObject({
    status: "ready",
    environment: "test",
    service: "Knowledge Intelligence Platform",
    dependencies: { postgres: "healthy", qdrant: "healthy" },
  });
});

function statusCard(page: Page, title: string, status: string) {
  return page.locator("section").filter({
    has: page.getByRole("heading", { name: title, exact: true }),
  }).getByText(status, { exact: true });
}

test("production gateway displays actual FastAPI, PostgreSQL and Qdrant health", async ({ page }) => {
  const live = page.waitForResponse((response) => matches(response, "/health", "GET"));
  const ready = page.waitForResponse((response) => matches(response, "/health/ready", "GET"));
  expect((await page.goto("/admin/health"))?.status()).toBe(200);
  await verifiedResponse(await live, 200);
  await verifiedResponse(await ready, 200);
  await expect(statusCard(page, "API availability", "Available")).toBeVisible();
  await expect(statusCard(page, "System readiness", "Ready")).toBeVisible();
  await expect(statusCard(page, "PostgreSQL", "Healthy")).toBeVisible();
  await expect(statusCard(page, "Qdrant", "Healthy")).toBeVisible();
  const diagnostics = page.locator("section").filter({
    has: page.getByRole("heading", { name: "Dependency readiness diagnostics", exact: true }),
  });
  await expect(diagnostics.getByText("test", { exact: true })).toBeVisible();
  await expect(diagnostics.getByText("200", { exact: true })).toBeVisible();
});

async function submitUpload(page: Page, filename: string, content: string, expectedStatus: number) {
  await page.getByRole("button", { name: "Upload document", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Upload document" });
  await dialog.getByLabel("Choose a document").setInputFiles({
    name: filename,
    mimeType: "text/plain",
    buffer: Buffer.from(content, "utf8"),
  });
  const responsePromise = page.waitForResponse(
    (response) => matches(response, "/documents", "POST"),
    { timeout: 90_000 },
  );
  await dialog.getByRole("button", { name: "Upload document", exact: true }).click();
  const response = await responsePromise;
  await verifiedResponse(response, expectedStatus);
  if (expectedStatus === 201) {
    const document: DocumentResponse = await response.json();
    expect(document.filename).toBe(filename);
    expect(document.status).toBe("completed");
    expect(document.indexing_status).toBe("completed");
    expect(document.chunk_count).toBeGreaterThan(0);
    expect(document.id).toMatch(/^[0-9a-f-]{36}$/i);
    await expect(dialog.getByRole("heading", { name: "Document ready" })).toBeVisible();
    await expect(dialog.getByText("Completed", { exact: true })).toBeVisible();
    await expect(dialog.getByText("Indexed", { exact: true })).toBeVisible();
    await dialog.getByRole("button", { name: "Done", exact: true }).click();
    await expect(dialog).not.toBeVisible();
    return document;
  }
  await expect(dialog.getByRole("heading", { name: "Upload not completed" })).toBeVisible();
  await expect(dialog.getByText(
    "A document with identical file contents already exists in the knowledge base.",
    { exact: true },
  )).toBeVisible();
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  return null;
}

async function selectDocument(page: Page, filename: string, previous?: string) {
  await page.getByRole("button", {
    name: previous ? "1 document selected" : "All knowledge sources",
    exact: true,
  }).click();
  const dialog = page.getByRole("dialog", { name: "Knowledge scope" });
  await dialog.getByRole("radio", { name: /Selected documents/ }).check();
  if (previous) {
    await dialog.getByRole("checkbox", { name: new RegExp(previous.replaceAll(".", "\\.")) }).uncheck();
  }
  await dialog.getByRole("checkbox", { name: new RegExp(filename.replaceAll(".", "\\.")) }).check();
  await dialog.getByRole("button", { name: "Apply scope", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole("button", { name: "1 document selected", exact: true })).toBeVisible();
}

async function ask(page: Page, documentId?: string) {
  await page.getByLabel("Your question").fill(question);
  const pending = page.waitForResponse(
    (response) => matches(response, "/questions/ask", "POST"),
    { timeout: 90_000 },
  );
  await page.getByRole("button", { name: "Ask question", exact: true }).click();
  const response = await pending;
  await verifiedResponse(response, 200);
  const payload: QuestionRequest = response.request().postDataJSON();
  expect(payload).toEqual(documentId ? { question, document_id: documentId } : { question });
  const result: QuestionAnswerResponse = await response.json();
  expect(result.question).toBe(question);
  return result;
}

async function inspectGroundedAnswer(page: Page, answer: QuestionAnswerResponse, document: DocumentResponse) {
  expect(answer.status).toBe("answered");
  expect(answer.answer).toBe(primarySentence);
  expect(answer.citations).toHaveLength(1);
  const citation = answer.citations[0];
  expect(citation.document_id).toBe(document.id);
  expect(citation.filename).toBe(document.filename);
  expect(citation.evidence).toContain(primarySentence);
  expect(citation.evidence).not.toContain("VIOLET-902");
  expect(citation.chunk_ids.length).toBeGreaterThan(0);
  expect(citation.chunk_ids.length).toBeLessThanOrEqual(document.chunk_count);
  const result = page.getByRole("region", { name: "Question result" });
  await expect(result.getByText("Answered", { exact: true })).toBeVisible();
  await expect(result.getByText(primarySentence, { exact: true })).toBeVisible();
  await result.getByRole("button", {
    name: `Inspect citation ${citation.citation_id}: ${document.filename}`,
    exact: true,
  }).click();
  const evidence = page.getByRole("dialog", { name: "Citation evidence" });
  await expect(evidence.getByRole("heading", { name: document.filename, exact: true })).toBeVisible();
  await expect(evidence.getByRole("heading", { name: "Source provenance", exact: true })).toBeVisible();
  await expect(evidence.getByRole("heading", { name: "Supporting evidence", exact: true })).toBeVisible();
  await expect(evidence.getByText(primarySentence, { exact: false })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(evidence).not.toBeVisible();
}

test("real browser upload-to-answer journey preserves document and citation scope", async ({ page }) => {
  // Keep the stateful journey in a single test. Its database and collection
  // are disposable and initially empty; retries and parallelism are disabled.
  expect((await page.goto("/documents"))?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "No knowledge sources yet" })).toBeVisible();

  const primary = await submitUpload(page, primaryFilename, primaryContent, 201);
  const distractor = await submitUpload(page, distractorFilename, distractorContent, 201);
  if (!primary || !distractor) throw new Error("Expected indexed upload responses.");
  expect(primary.id).not.toBe(distractor.id);
  await expect(page.getByText("2 documents", { exact: true })).toBeVisible();

  // A duplicate is submitted through the real browser form and rejected by FastAPI.
  await submitUpload(page, "duplicate_falcon.txt", primaryContent, 409);
  await expect(page.getByText("2 documents", { exact: true })).toBeVisible();
  const list = await page.request.get(gateway + "/documents?limit=10&offset=0");
  expect(list.status()).toBe(200);
  expect(list.headers()[runHeader]).toBe(runId);
  const snapshot: DocumentListResponse = await list.json();
  expect(snapshot.total).toBe(2);
  expect(snapshot.items.map((document) => document.id).sort()).toEqual(
    [primary.id, distractor.id].sort(),
  );

  const detailPending = page.waitForResponse(
    (response) => matches(response, `/documents/${primary.id}`, "GET"),
  );
  await page.getByRole("button", { name: `View details for ${primary.filename}` }).click();
  const detailResponse = await detailPending;
  await verifiedResponse(detailResponse, 200);
  const detail: DocumentDetailResponse = await detailResponse.json();
  expect(detail.id).toBe(primary.id);
  expect(detail.chunk_count).toBe(primary.chunk_count);
  expect(detail).not.toHaveProperty("storage_path");
  expect(detail).not.toHaveProperty("sha256");
  const dialog = page.getByRole("dialog", { name: "Document details" });
  await expect(dialog.getByRole("heading", { name: primary.filename })).toBeVisible();
  await expect(dialog.getByText("Completed", { exact: true })).toBeVisible();
  await expect(dialog.getByText("Indexed", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();

  expect((await page.goto("/assistant"))?.status()).toBe(200);
  await inspectGroundedAnswer(page, await ask(page), primary);
  await selectDocument(page, primaryFilename);
  await inspectGroundedAnswer(page, await ask(page, primary.id), primary);

  // Selecting only the distractor must produce a real abstention, not reuse
  // the previously displayed answer or widen the search automatically.
  await selectDocument(page, distractorFilename, primaryFilename);
  const rejected = await ask(page, distractor.id);
  expect(rejected.status).toBe("insufficient_evidence");
  expect(rejected.answer).toBe(abstention);
  expect(rejected.citations).toEqual([]);
  const result = page.getByRole("region", { name: "Question result" });
  await expect(result.getByText("Insufficient evidence", { exact: true })).toBeVisible();
  await expect(result.getByText(abstention, { exact: true })).toBeVisible();
  await expect(result.getByRole("heading", { name: "Supporting sources" })).toHaveCount(0);
  await expect(result.getByText(primarySentence, { exact: true })).toHaveCount(0);
});
