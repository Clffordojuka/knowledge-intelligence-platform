import { expect, test as base, type Locator, type Page } from "@playwright/test";

type Endpoint = "liveness" | "readiness";
type Dependency = "healthy" | "unavailable";
type Reply =
  | { status: number; body: unknown; wait?: Promise<void>; allowAbort?: boolean }
  | { networkFailure: true };
type Gateway = {
  requests: { endpoint: Endpoint; correlationId: string }[];
  set: (endpoint: Endpoint, reply: Reply) => void;
  hold: (endpoint: Endpoint, reply: { status: number; body: unknown }, allowAbort?: boolean) => () => void;
};

const service = "KIP Browser Test Service";
const environment = "browser-test";
const paths: Record<Endpoint, string> = {
  liveness: "/api/kip/health",
  readiness: "/api/kip/health/ready",
};

function livenessReply(): Reply {
  return { status: 200, body: { status: "ok", service, environment } };
}

function readinessReply(postgres: Dependency = "healthy", qdrant: Dependency = "healthy") {
  const healthy = postgres === "healthy" && qdrant === "healthy";
  return {
    status: healthy ? 200 : 503,
    body: {
      status: healthy ? "ready" : "not_ready",
      service, environment, dependencies: { postgres, qdrant },
    },
  };
}

const test = base.extend<{ gateway: Gateway }>({
  gateway: [async ({ context }, provideFixture) => {
    const requests: Gateway["requests"] = [];
    const unexpected: string[] = [];
    const releases: (() => void)[] = [];
    const replies: Record<Endpoint, Reply> = {
      liveness: livenessReply(), readiness: readinessReply(),
    };
    await context.route("**/api/kip/**", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const endpoint = url.pathname === paths.liveness ? "liveness"
        : url.pathname === paths.readiness ? "readiness" : null;
      if (!endpoint || request.method() !== "GET" || url.search) {
        unexpected.push(`${request.method()} ${url.pathname}${url.search}`);
        await route.abort("blockedbyclient");
        return;
      }
      const correlationId = `kip-health-browser-${endpoint}-${requests.length + 1}`;
      requests.push({ endpoint, correlationId });
      const reply = replies[endpoint];
      if ("networkFailure" in reply) {
        await route.abort("failed");
        return;
      }
      if (reply.wait) await reply.wait;
      try {
        await route.fulfill({
          status: reply.status,
          headers: { "content-type": "application/json", "x-correlation-id": correlationId },
          body: JSON.stringify(reply.body),
        });
      } catch (error) {
        // The deadline test deliberately abandons an outstanding request.
        if (!reply.allowAbort) throw error;
      }
    });
    try {
      await provideFixture({
        requests,
        set: (endpoint, reply) => { replies[endpoint] = reply; },
        hold: (endpoint, reply, allowAbort = false) => {
          let release!: () => void;
          const wait = new Promise<void>((resolve) => { release = resolve; });
          releases.push(release);
          replies[endpoint] = { ...reply, wait, allowAbort };
          return release;
        },
      });
      expect(unexpected, "Unexpected application gateway requests").toEqual([]);
    } finally {
      for (const release of releases) release();
    }
  }, { auto: true }],
});

function section(page: Page, heading: string) {
  return page.locator("section").filter({
    has: page.getByRole("heading", { name: heading, exact: true }),
  });
}

function card(page: Page, heading: string, status: string) {
  return section(page, heading).getByText(status, { exact: true });
}

function diagnostic(page: Page, endpoint: Endpoint) {
  return section(page, endpoint === "liveness" ? "API liveness diagnostics" : "Dependency readiness diagnostics");
}

function field(diagnostics: Locator, label: string) {
  return diagnostics.locator("dt").filter({ hasText: new RegExp(`^${label}$`) }).locator("xpath=following-sibling::dd");
}

function autoRefresh(page: Page) {
  return page.getByRole("checkbox", { name: "Auto-refresh every 60 seconds" });
}

function refresh(page: Page) {
  return page.getByRole("button", { name: "Refresh now", exact: true });
}

async function openHealth(page: Page) {
  const response = await page.goto("/admin/health");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "System Health", exact: true })).toBeVisible();
}

async function healthy(page: Page) {
  await expect(card(page, "API availability", "Available")).toBeVisible();
  await expect(card(page, "System readiness", "Ready")).toBeVisible();
  await expect(card(page, "PostgreSQL", "Healthy")).toBeVisible();
  await expect(card(page, "Qdrant", "Healthy")).toBeVisible();
  await expect(refresh(page)).toBeEnabled();
}

async function unknownReadiness(page: Page) {
  await expect(card(page, "System readiness", "Unknown")).toBeVisible();
  await expect(card(page, "PostgreSQL", "Unknown")).toBeVisible();
  await expect(card(page, "Qdrant", "Unknown")).toBeVisible();
  const details = diagnostic(page, "readiness");
  await expect(field(details, "Service")).toHaveText("Not verified");
  await expect(field(details, "Environment")).toHaveText("Not verified");
  await expect(details.getByText("Check failed", { exact: true })).toBeVisible();
}

function counts(gateway: Gateway) {
  return {
    liveness: gateway.requests.filter((request) => request.endpoint === "liveness").length,
    readiness: gateway.requests.filter((request) => request.endpoint === "readiness").length,
  };
}

test("healthy startup reports validated dependency and request diagnostics once", async ({ page, gateway }) => {
  await openHealth(page);
  await healthy(page);
  await expect(autoRefresh(page)).not.toBeChecked();
  for (const endpoint of ["liveness", "readiness"] as const) {
    const details = diagnostic(page, endpoint);
    await expect(details.getByText(endpoint === "liveness" ? "GET /health" : "GET /health/ready", { exact: true })).toBeVisible();
    await expect(field(details, "Service")).toHaveText(service);
    await expect(field(details, "Environment")).toHaveText(environment);
    await expect(field(details, "HTTP status")).toHaveText("200");
    await expect(field(details, "Request latency")).toHaveText(/^\d+(?:\.\d+)? (?:ms|s)$/);
    await expect(field(details, "Last completed check")).toHaveText(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC$/);
    const correlationId = gateway.requests.find((request) => request.endpoint === endpoint)?.correlationId;
    expect(correlationId).toBeTruthy();
    await expect(details.getByText(correlationId!, { exact: true })).toBeVisible();
  }
  expect(counts(gateway)).toEqual({ liveness: 1, readiness: 1 });
});

for (const scenario of [
  { name: "PostgreSQL unavailable", postgres: "unavailable", qdrant: "healthy" },
  { name: "Qdrant unavailable", postgres: "healthy", qdrant: "unavailable" },
  { name: "both dependencies unavailable", postgres: "unavailable", qdrant: "unavailable" },
] as const) {
  test(`valid HTTP 503 readiness preserves actual dependency states: ${scenario.name}`, async ({ page, gateway }) => {
    gateway.set("readiness", readinessReply(scenario.postgres, scenario.qdrant));
    await openHealth(page);
    await expect(card(page, "API availability", "Available")).toBeVisible();
    await expect(card(page, "System readiness", "Not ready")).toBeVisible();
    await expect(card(page, "PostgreSQL", scenario.postgres === "healthy" ? "Healthy" : "Unavailable")).toBeVisible();
    await expect(card(page, "Qdrant", scenario.qdrant === "healthy" ? "Healthy" : "Unavailable")).toBeVisible();
    const details = diagnostic(page, "readiness");
    await expect(details.getByText("Required dependencies unavailable", { exact: true })).toBeVisible();
    await expect(details.getByText("Check failed", { exact: true })).toHaveCount(0);
    await expect(field(details, "HTTP status")).toHaveText("503");
    await expect(field(details, "Service")).toHaveText(service);
    expect(counts(gateway)).toEqual({ liveness: 1, readiness: 1 });
  });
}

for (const scenario of [
  { name: "missing dependency field", body: { status: "not_ready", service, environment, dependencies: { postgres: "unavailable" } } },
  { name: "inconsistent status", body: { status: "ready", service, environment, dependencies: { postgres: "healthy", qdrant: "healthy" } } },
]) {
  test(`malformed HTTP 503 readiness is not interpreted as a valid outage: ${scenario.name}`, async ({ page, gateway }) => {
    gateway.set("readiness", { status: 503, body: scenario.body });
    await openHealth(page);
    await expect(card(page, "API availability", "Available")).toBeVisible();
    await unknownReadiness(page);
    const details = diagnostic(page, "readiness");
    await expect(field(details, "HTTP status")).toHaveText("503");
    await expect(details.getByText("The health response did not match the expected contract.", { exact: true })).toBeVisible();
    await expect(details.getByText("Required dependencies unavailable", { exact: true })).toHaveCount(0);
    expect(counts(gateway)).toEqual({ liveness: 1, readiness: 1 });
  });
}

test("a failed liveness request does not invalidate independently verified readiness", async ({ page, gateway }) => {
  gateway.set("liveness", { networkFailure: true });
  await openHealth(page);
  await expect(card(page, "API availability", "Unknown")).toBeVisible();
  await expect(card(page, "System readiness", "Ready")).toBeVisible();
  await expect(card(page, "PostgreSQL", "Healthy")).toBeVisible();
  await expect(card(page, "Qdrant", "Healthy")).toBeVisible();
  const details = diagnostic(page, "liveness");
  await expect(details.getByText("The health endpoint could not be reached.", { exact: true })).toBeVisible();
  await expect(field(details, "HTTP status")).toHaveText("Not available");
  await expect(field(details, "Service")).toHaveText("Not verified");
  gateway.set("liveness", livenessReply());
  await refresh(page).click();
  await healthy(page);
  expect(counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
});

test("manual refresh independently completes liveness and prevents overlapping checks", async ({ page, gateway }) => {
  await openHealth(page);
  await healthy(page);
  const previous = gateway.requests.find((request) => request.endpoint === "readiness")!.correlationId;
  const release = gateway.hold("readiness", readinessReply("unavailable", "healthy"));
  try {
    await refresh(page).click();
    await expect.poll(() => counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
    const pending = page.getByRole("button", { name: "Checking...", exact: true });
    await expect(pending).toBeDisabled();
    await expect(card(page, "API availability", "Available")).toBeVisible();
    await expect(card(page, "System readiness", "Checking")).toBeVisible();
    await expect(card(page, "PostgreSQL", "Checking")).toBeVisible();
    const details = diagnostic(page, "readiness");
    await expect(details.getByText("Showing the previous completed check while refreshing.", { exact: true })).toBeVisible();
    await expect(details.getByText(previous, { exact: true })).toBeVisible();
    expect(counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
  } finally {
    release();
  }
  await expect(card(page, "System readiness", "Not ready")).toBeVisible();
  await expect(card(page, "PostgreSQL", "Unavailable")).toBeVisible();
  await expect(refresh(page)).toBeEnabled();
  gateway.set("readiness", readinessReply());
  await refresh(page).click();
  await healthy(page);
  expect(counts(gateway)).toEqual({ liveness: 3, readiness: 3 });
});

test("readiness request deadline clears stale metadata while liveness remains available", async ({ page, gateway }) => {
  await page.clock.install();
  await openHealth(page);
  await healthy(page);
  const release = gateway.hold("readiness", readinessReply(), true);
  try {
    await refresh(page).click();
    await expect.poll(() => counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
    await expect(card(page, "API availability", "Available")).toBeVisible();
    await expect(card(page, "System readiness", "Checking")).toBeVisible();
    await page.clock.fastForward(30_100);
    await unknownReadiness(page);
    const details = diagnostic(page, "readiness");
    await expect(details.getByText("The health check exceeded its request deadline.", { exact: true })).toBeVisible();
    await expect(field(details, "HTTP status")).toHaveText("Not available");
    await expect(field(details, "Request latency")).toHaveText(/^30(?:\.\d+)? s$/);
    await expect(refresh(page)).toBeEnabled();
  } finally {
    release();
  }
  gateway.set("readiness", readinessReply());
  await refresh(page).click();
  await healthy(page);
  expect(counts(gateway)).toEqual({ liveness: 3, readiness: 3 });
});

test("automatic refresh is opt-in, produces one pair per interval, and stops when disabled", async ({ page, gateway }) => {
  await page.clock.install();
  await openHealth(page);
  await healthy(page);
  await expect(autoRefresh(page)).not.toBeChecked();
  await page.clock.fastForward(60_100);
  expect(counts(gateway)).toEqual({ liveness: 1, readiness: 1 });
  await autoRefresh(page).check();
  await expect(autoRefresh(page)).toBeChecked();
  await expect.poll(() => page.evaluate(() =>
    JSON.parse(localStorage.getItem("kip-workspace-preferences") ?? "{}").healthAutoRefresh
  )).toBe(true);
  // Allow query observers to apply the preference before advancing their interval.
  await page.clock.runFor(100);
  await page.clock.fastForward(60_100);
  await expect.poll(() => counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
  await healthy(page);
  await autoRefresh(page).uncheck();
  await expect.poll(() => page.evaluate(() =>
    JSON.parse(localStorage.getItem("kip-workspace-preferences") ?? "{}").healthAutoRefresh
  )).toBe(false);
  await page.clock.runFor(100);
  await page.clock.fastForward(60_100);
  expect(counts(gateway)).toEqual({ liveness: 2, readiness: 2 });
});
