import {
  expect,
  test as base,
  type Page,
  type Route,
} from "@playwright/test";
import type {
  DocumentDetailResponse,
  DocumentResponse,
  DocumentListResponse,
} from "../../src/lib/api/contracts/documents";

type UploadPlan = {
  document: DocumentDetailResponse;
  content: string;
  status: 201 | 409;
};

type IndexOutcome = "failed" | "completed";

type DocumentsGateway = {
  requests: string[];
  seed: (documents: DocumentDetailResponse[]) => void;
  setListUnavailable: (unavailable: boolean) => void;
  allowUpload: (plan: UploadPlan) => void;
  allowIndexing: (id: string, outcomes: IndexOutcome[]) => void;
  setDetailUnavailable: (id: string | null) => void;
};

const prefix = "/api/kip/documents";
const requestId = "kip-documents-browser-acceptance";

function document(
  number: number,
  overrides: Partial<DocumentDetailResponse> = {},
): DocumentDetailResponse {
  return {
    id: `a1410000-0000-4000-8000-${String(number).padStart(12, "0")}`,
    filename: `browser-document-${String(number).padStart(2, "0")}.txt`,
    content_type: "text/plain",
    file_size_bytes: 2048,
    status: "completed",
    indexing_status: "completed",
    created_at: "2026-12-20T10:00:00Z",
    updated_at: "2026-12-20T10:05:00Z",
    chunk_count: 3,
    page_count: null,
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

async function respond(route: Route, status: number, body: unknown) {
  await route.fulfill({
    status,
    contentType: "application/json",
    headers: { "X-Correlation-ID": requestId },
    body: JSON.stringify(body),
  });
}

// A test-scoped stateful fixture, never a real backend. Each context
// receives its own documents, mutation plans and request ledger.
const test = base.extend<{ gateway: DocumentsGateway }>({
  gateway: [
    async ({ context }, use) => {
      let documents: DocumentDetailResponse[] = [];
      let listUnavailable = false;
      let detailUnavailable: string | null = null;
      let upload: UploadPlan | undefined;
      const indexPlans = new Map<string, IndexOutcome[]>();
      const requests: string[] = [];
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

        if (request.method() === "GET" && url.pathname === prefix) {
          const limit = Number(url.searchParams.get("limit"));
          const offset = Number(url.searchParams.get("offset"));

          if (
            ![10, 20, 50].includes(limit) ||
            !url.searchParams.has("offset") ||
            !Number.isSafeInteger(offset) ||
            offset < 0 ||
            Array.from(url.searchParams.keys()).length !== 2
          ) {
            await reject("Invalid browser pagination parameters");
            return;
          }

          if (listUnavailable) {
            await respond(route, 503, { detail: "Test library unavailable" });
            return;
          }

          const result: DocumentListResponse = {
            items: documents.slice(offset, offset + limit).map(summary),
            total: documents.length,
            limit,
            offset,
          };
          await respond(route, 200, result);
          return;
        }

        if (
          request.method() === "POST" &&
          url.pathname === prefix &&
          !url.search &&
          upload
        ) {
          const plan = upload;
          upload = undefined; // Only one submission is permitted per plan.
          const contentType = request.headers()["content-type"] ?? "";
          const body = request.postDataBuffer()?.toString("utf8") ?? "";

          if (
            !contentType.startsWith("multipart/form-data;") ||
            !body.includes(`name="file"; filename="${plan.document.filename}"`) ||
            !body.includes(plan.content)
          ) {
            await reject("Unexpected multipart upload payload");
            return;
          }

          if (plan.status === 409) {
            await respond(route, 409, { detail: "Duplicate test document" });
          } else {
            documents.unshift({ ...plan.document });
            await respond(route, 201, summary(plan.document));
          }
          return;
        }

        const detail = documents.find(
          (item) => url.pathname === `${prefix}/${item.id}`,
        );

        if (request.method() === "GET" && detail && !url.search) {
          if (detailUnavailable === detail.id) {
            await respond(route, 503, { detail: "Test detail unavailable" });
          } else {
            await respond(route, 200, detail);
          }
          return;
        }

        const indexing = documents.find(
          (item) => url.pathname === `${prefix}/${item.id}/index`,
        );

        if (request.method() === "POST" && indexing && !url.search) {
          const outcome = indexPlans.get(indexing.id)?.shift();
          if (!outcome) {
            await reject("Unplanned indexing mutation");
            return;
          }

          if (outcome === "failed") {
            await respond(route, 422, { detail: "Test indexing unavailable" });
          } else {
            indexing.indexing_status = "completed";
            indexing.updated_at = "2026-12-20T10:10:00Z";
            await respond(route, 200, summary(indexing));
          }
          return;
        }

        await reject("Unexpected document gateway request");
      });

      await use({
        requests,
        seed(items) {
          documents = items.map((item) => ({ ...item }));
        },
        setListUnavailable(unavailable) {
          listUnavailable = unavailable;
        },
        allowUpload(plan) {
          upload = plan;
        },
        allowIndexing(id, outcomes) {
          indexPlans.set(id, [...outcomes]);
        },
        setDetailUnavailable(id) {
          detailUnavailable = id;
        },
      });

      expect(unexpected, "Unexpected application gateway requests").toEqual([]);
    },
    { auto: true },
  ],
});

function library(page: Page) {
  return page.getByRole("region", { name: "Document library", exact: true });
}

function pagination(page: Page) {
  return page.getByRole("navigation", {
    name: "Document pagination",
    exact: true,
  });
}

function detailButton(page: Page, item: DocumentResponse) {
  return library(page).getByRole("button", {
    name: `View details for ${item.filename}`,
    exact: true,
  });
}

function mutationRequests(gateway: DocumentsGateway) {
  return gateway.requests.filter((request) => request.startsWith("POST "));
}

async function openDocuments(page: Page) {
  const response = await page.goto("/documents");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", {
    name: "Knowledge Sources",
    exact: true,
  })).toBeVisible();
}

async function expectRange(
  page: Page,
  first: number,
  last: number,
  total: number,
) {
  await expect(pagination(page)).toContainText(
    `Showing ${first}-${last} of ${total} documents`,
  );
  await expect(library(page)).toHaveAttribute("aria-busy", "false");
}

async function openDetail(page: Page, item: DocumentResponse) {
  await detailButton(page, item).click();
  const dialog = page.getByRole("dialog", {
    name: "Document details",
    exact: true,
  });
  await expect(dialog).toBeVisible();
  return dialog;
}

async function openUpload(page: Page) {
  await page.getByRole("button", {
    name: "Upload document",
    exact: true,
  }).click();
  const dialog = page.getByRole("dialog", {
    name: "Upload document",
    exact: true,
  });
  await expect(dialog).toBeVisible();
  return dialog;
}

test("empty document library shows an explicit empty state", async ({
  page,
  gateway,
}) => {
  await openDocuments(page);
  await expect(library(page).getByText("0 documents", { exact: true }))
    .toBeVisible();
  await expect(library(page).getByRole("heading", {
    name: "No knowledge sources yet",
    exact: true,
  })).toBeVisible();
  await expectRange(page, 0, 0, 0);
  await expect(pagination(page).getByRole("button", { name: "Previous" }))
    .toBeDisabled();
  await expect(pagination(page).getByRole("button", { name: "Next" }))
    .toBeDisabled();
  expect(gateway.requests).toContain(`GET ${prefix}?limit=10&offset=0`);
  expect(mutationRequests(gateway)).toEqual([]);
});

for (const layout of [
  { name: "desktop", width: 1440, height: 900, collectionRole: "table" },
  { name: "mobile", width: 375, height: 812, collectionRole: "list" },
] as const) {
  test(`document library renders correct details on ${layout.name}`, async ({
    page,
    gateway,
  }) => {
    const first = document(1);
    const second = document(2, { indexing_status: "failed" });
    gateway.seed([first, second]);

    await page.setViewportSize({ width: layout.width, height: layout.height });
    await openDocuments(page);
    await expect(library(page).getByRole(layout.collectionRole, {
      name: "Knowledge source documents",
    })).toBeVisible();

    await expectRange(page, 1, 2, 2);
    await expect(detailButton(page, first)).toBeVisible();
    await expect(detailButton(page, second)).toBeVisible();

    const dialog = await openDetail(page, second);
    await expect(dialog.getByRole("heading", { name: second.filename }))
      .toBeVisible();
    await expect(dialog.getByText(second.id, { exact: true })).toBeVisible();

    const lifecycle = dialog.getByRole("region", { name: "Document lifecycle" });
    await expect(lifecycle.getByText("Completed", { exact: true })).toBeVisible();
    await expect(lifecycle.getByText("Failed", { exact: true })).toBeVisible();
    await expect(dialog.getByRole("heading", { name: "Extraction metadata" }))
      .toBeVisible();
    await expect(dialog.getByRole("heading", { name: "File information" }))
      .toBeVisible();

    expect(gateway.requests).toContain(`GET ${prefix}/${second.id}`);
    expect(gateway.requests).not.toContain(`GET ${prefix}/${first.id}`);

    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(detailButton(page, second)).toBeFocused();
    expect(mutationRequests(gateway)).toEqual([]);
  });
}

test("saved page size controls pagination and cross-tab changes reset the offset", async ({
  page,
  context,
  gateway,
}) => {
  const documents = Array.from({ length: 23 }, (_, index) => document(index + 1));
  gateway.seed(documents);

  await page.goto("/settings");
  const setting = page.getByRole("region", { name: "Workspace preferences" })
    .getByRole("combobox");
  await setting.selectOption("20");
  await expect(setting).toHaveValue("20");

  await openDocuments(page);
  await expectRange(page, 1, 20, 23);
  await expect(detailButton(page, documents[19])).toBeVisible();
  await expect(detailButton(page, documents[20])).toHaveCount(0);
  await expect(pagination(page).getByRole("button", { name: "Previous" }))
    .toBeDisabled();

  await pagination(page).getByRole("button", { name: "Next" }).click();
  await expectRange(page, 21, 23, 23);
  await expect(detailButton(page, documents[20])).toBeVisible();
  await expect(detailButton(page, documents[0])).toHaveCount(0);
  await expect(pagination(page).getByRole("button", { name: "Next" }))
    .toBeDisabled();

  await pagination(page).getByRole("button", { name: "Previous" }).click();
  await expectRange(page, 1, 20, 23);
  await pagination(page).getByRole("button", { name: "Next" }).click();
  await expectRange(page, 21, 23, 23);

  const other = await context.newPage();
  try {
    await other.goto("/settings");
    const otherSetting = other.getByRole("region", {
      name: "Workspace preferences",
    }).getByRole("combobox");
    await expect(otherSetting).toHaveValue("20");
    await otherSetting.selectOption("10");

    await expectRange(page, 1, 10, 23);
    await expect(detailButton(page, documents[0])).toBeVisible();
    await expect(detailButton(page, documents[10])).toHaveCount(0);
    await expect(pagination(page).getByRole("button", { name: "Previous" }))
      .toBeDisabled();
  } finally {
    await other.close();
  }

  expect(gateway.requests).toContain(`GET ${prefix}?limit=20&offset=0`);
  expect(gateway.requests).toContain(`GET ${prefix}?limit=20&offset=20`);
  expect(gateway.requests).toContain(`GET ${prefix}?limit=10&offset=0`);
  expect(mutationRequests(gateway)).toEqual([]);
});

for (const scenario of [
  { indexingStatus: "completed", heading: "Document ready", badge: "Indexed" },
  { indexingStatus: "failed", heading: "Document uploaded", badge: "Failed" },
] as const) {
  test(`valid upload submits multipart data and reports ${scenario.indexingStatus} indexing`, async ({
    page,
    gateway,
  }) => {
    const content = "Synthetic KIP browser acceptance document.";
    const item = document(100, {
      filename: "browser-upload.txt",
      file_size_bytes: Buffer.byteLength(content),
      indexing_status: scenario.indexingStatus,
      chunk_count: 1,
    });
    gateway.allowUpload({ document: item, content, status: 201 });

    await openDocuments(page);
    await expectRange(page, 0, 0, 0);
    const dialog = await openUpload(page);
    const submit = dialog.getByRole("button", { name: "Upload document" });
    await expect(submit).toBeDisabled();

    await dialog.getByLabel("Choose a document").setInputFiles({
      name: item.filename,
      mimeType: item.content_type,
      buffer: Buffer.from(content),
    });
    await expect(submit).toBeEnabled();
    await submit.click();

    await expect(dialog.getByRole("heading", { name: scenario.heading }))
      .toBeVisible();
    await expect(dialog.getByText(item.filename, { exact: true })).toBeVisible();
    await expect(dialog.getByText(scenario.badge, { exact: true })).toBeVisible();

    await dialog.getByRole("button", { name: "Done", exact: true }).click();
    await expect(dialog).toBeHidden();
    await expectRange(page, 1, 1, 1);
    await expect(detailButton(page, item)).toBeVisible();
    expect(mutationRequests(gateway)).toEqual([`POST ${prefix}`]);
  });
}

test("unsupported and empty files are rejected before any upload request", async ({
  page,
  gateway,
}) => {
  await openDocuments(page);
  const dialog = await openUpload(page);
  const input = dialog.getByLabel("Choose a document");
  const submit = dialog.getByRole("button", { name: "Upload document" });

  await input.setInputFiles({
    name: "unsupported.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("test,value"),
  });
  await expect(dialog.getByRole("alert")).toContainText(
    "Only PDF and TXT files are supported.",
  );
  await expect(input).toHaveAttribute("aria-invalid", "true");
  await expect(submit).toBeDisabled();

  await input.setInputFiles({
    name: "empty.txt",
    mimeType: "text/plain",
    buffer: Buffer.alloc(0),
  });
  await expect(dialog.getByRole("alert")).toContainText(
    "Empty files are not allowed.",
  );
  await expect(submit).toBeDisabled();

  await dialog.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(input).toHaveAttribute("aria-invalid", "false");
  await expect(submit).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog).toBeHidden();
  expect(mutationRequests(gateway)).toEqual([]);
});

test("duplicate upload reports the conflict and preserves the existing library", async ({
  page,
  gateway,
}) => {
  const content = "Synthetic duplicate document.";
  const item = document(101, {
    filename: "browser-duplicate.txt",
    file_size_bytes: Buffer.byteLength(content),
  });
  gateway.seed([item]);
  gateway.allowUpload({ document: item, content, status: 409 });

  await openDocuments(page);
  await expectRange(page, 1, 1, 1);
  const dialog = await openUpload(page);
  await dialog.getByLabel("Choose a document").setInputFiles({
    name: item.filename,
    mimeType: item.content_type,
    buffer: Buffer.from(content),
  });
  const submit = dialog.getByRole("button", { name: "Upload document" });
  await submit.click();

  const alert = dialog.getByRole("alert");
  await expect(alert).toContainText("Upload not completed");
  await expect(alert).toContainText(
    "A document with identical file contents already exists in the knowledge base.",
  );
  await expect(alert).toContainText(`Request ID: ${requestId}`);
  await expect(submit).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(dialog).toBeHidden();

  await expectRange(page, 1, 1, 1);
  await expect(detailButton(page, item)).toBeVisible();
  expect(mutationRequests(gateway)).toEqual([`POST ${prefix}`]);
});

test("failed indexing can be retried and a successful retry refreshes lifecycle status", async ({
  page,
  gateway,
}) => {
  const item = document(1, { indexing_status: "failed" });
  gateway.seed([item]);
  gateway.allowIndexing(item.id, ["failed", "completed"]);

  await openDocuments(page);
  const dialog = await openDetail(page, item);
  const retry = dialog.getByRole("button", { name: "Retry indexing" });
  await expect(retry).toBeEnabled();
  await retry.click();

  const alert = dialog.getByRole("alert");
  await expect(alert).toContainText("Indexing request unsuccessful");
  await expect(alert).toContainText(`Request ID: ${requestId}`);
  await expect(retry).toBeEnabled();
  await retry.click();

  await expect(dialog.getByText("Document indexing completed successfully.", {
    exact: true,
  })).toBeVisible();
  await expect(dialog.getByRole("region", { name: "Document lifecycle" })
    .getByText("Indexed", { exact: true })).toBeVisible();

  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(library(page).getByRole("row").filter({
    has: page.getByRole("button", { name: `View details for ${item.filename}` }),
  }).getByText("Indexed", { exact: true })).toBeVisible();

  expect(mutationRequests(gateway)).toEqual([
    `POST ${prefix}/${item.id}/index`,
    `POST ${prefix}/${item.id}/index`,
  ]);
});

test("document library recovers from an HTTP failure with an explicit retry", async ({
  page,
  gateway,
}) => {
  const item = document(1);
  gateway.seed([item]);
  gateway.setListUnavailable(true);

  await openDocuments(page);
  const alert = library(page).getByRole("alert");
  await expect(alert).toContainText("Unable to load documents", {
    timeout: 15000,
  });
  await expect(alert).toContainText(`Request ID: ${requestId}`);
  await expect(detailButton(page, item)).toHaveCount(0);

  gateway.setListUnavailable(false);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expectRange(page, 1, 1, 1);
  await expect(detailButton(page, item)).toBeVisible();
  await expect(alert).toHaveCount(0);
  expect(mutationRequests(gateway)).toEqual([]);
});

test("document detail errors recover without showing unverified metadata", async ({
  page,
  gateway,
}) => {
  const item = document(1);
  gateway.seed([item]);
  gateway.setDetailUnavailable(item.id);

  await openDocuments(page);
  const dialog = await openDetail(page, item);
  const alert = dialog.getByRole("alert");
  await expect(alert).toContainText("Unable to load document details", {
    timeout: 15000,
  });
  await expect(alert).toContainText(`Request ID: ${requestId}`);
  await expect(dialog.getByText(item.id, { exact: true })).toHaveCount(0);

  gateway.setDetailUnavailable(null);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(dialog.getByText(item.id, { exact: true })).toBeVisible();
  await expect(alert).toHaveCount(0);
  expect(mutationRequests(gateway)).toEqual([]);
});
