import { expect, test as base, type Page } from "@playwright/test";

type HealthResponse = {
  status: number;
  body: unknown;
};

type GatewayFixture = {
  requests: string[];
  setHealthResponse: (response: HealthResponse) => void;
};

// All gateway traffic is intercepted in the browser context, including
// traffic from additional tabs. Only explicitly configured liveness probes
// are permitted; unexpected requests fail the test instead of reaching KIP.
const test = base.extend<{ gateway: GatewayFixture }>({
  gateway: [
    async ({ context }, use) => {
      const requests: string[] = [];
      const unexpected: string[] = [];
      let healthResponse: HealthResponse | undefined;

      await context.route("**/api/kip/**", async (route) => {
        const request = route.request();
        const url = new URL(request.url());
        const signature = `${request.method()} ${url.pathname}${url.search}`;
        requests.push(signature);

        if (
          signature === "GET /api/kip/health" &&
          healthResponse !== undefined
        ) {
          await route.fulfill({
            status: healthResponse.status,
            contentType: "application/json",
            headers: {
              "X-Correlation-ID": "kip-settings-browser-acceptance",
            },
            body: JSON.stringify(healthResponse.body),
          });
          return;
        }

        unexpected.push(signature);
        await route.abort("blockedbyclient");
      });

      await use({
        requests,
        setHealthResponse(response) {
          healthResponse = response;
        },
      });

      expect(unexpected, "Unexpected application gateway requests").toEqual([]);
    },
    { auto: true },
  ],
});

const healthyResponse: HealthResponse = {
  status: 200,
  body: {
    status: "ok",
    service: "KIP Browser Test Service",
    environment: "browser-test",
  },
};

const preferenceKey = "kip-workspace-preferences";

function preferences(page: Page) {
  const region = page.getByRole("region", {
    name: "Workspace preferences",
    exact: true,
  });

  return {
    pageSize: region.getByRole("combobox"),
    autoRefresh: region.getByRole("checkbox", {
      name: "Auto-refresh System Health every 60 seconds",
      exact: true,
    }),
    reset: page.getByRole("button", {
      name: "Restore defaults",
      exact: true,
    }),
  };
}

async function expectPreferences(
  page: Page,
  pageSize: number,
  autoRefresh: boolean,
) {
  const controls = preferences(page);
  await expect(controls.pageSize).toBeEnabled();
  await expect(controls.autoRefresh).toBeEnabled();
  await expect(controls.pageSize).toHaveValue(String(pageSize));

  if (autoRefresh) {
    await expect(controls.autoRefresh).toBeChecked();
  } else {
    await expect(controls.autoRefresh).not.toBeChecked();
  }
}

async function expectStoredPreferences(
  page: Page,
  documentPageSize: number,
  healthAutoRefresh: boolean,
) {
  await expect
    .poll(() =>
      page.evaluate(
        (key) => JSON.parse(localStorage.getItem(key) ?? "null"),
        preferenceKey,
      ),
    )
    .toEqual({ version: 1, documentPageSize, healthAutoRefresh });
}

function themeRadio(page: Page, name: "Light" | "Dark" | "System") {
  return page.getByRole("region", { name: "Appearance", exact: true })
    .getByRole("radio", { name, exact: true });
}

async function chooseTheme(page: Page, name: "Light" | "Dark" | "System") {
  const radio = themeRadio(page, name);
  await expect(radio).toBeEnabled();
  // The native radio is visually hidden; click its visible label instead.
  await page
    .getByRole("region", { name: "Appearance", exact: true })
    .getByText(name, { exact: true })
    .click();
  await expect(radio).toBeChecked();
}

function platform(page: Page) {
  return page.getByRole("region", {
    name: "Platform information",
    exact: true,
  });
}

function checkConnection(page: Page) {
  return platform(page).getByRole("button", {
    name: "Check connection",
    exact: true,
  });
}

async function expectVerifiedPlatform(page: Page) {
  const region = platform(page);
  await expect(region.getByText("KIP Browser Test Service", { exact: true }))
    .toBeVisible();
  await expect(region.getByText("browser-test", { exact: true })).toBeVisible();
  await expect(region.getByText("Not verified", { exact: true })).toHaveCount(0);
  await expect(checkConnection(page)).toBeEnabled();
}

test.beforeEach(async ({ page }) => {
  const response = await page.goto("/settings");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { name: "Settings", exact: true }))
    .toBeVisible();
});

test("workspace preferences use the defaults and survive reload", async ({
  page,
  gateway,
}) => {
  await expectPreferences(page, 10, false);
  const controls = preferences(page);
  await expect(controls.reset).toBeDisabled();

  await controls.pageSize.selectOption("20");
  await controls.autoRefresh.check();

  await expectPreferences(page, 20, true);
  await expectStoredPreferences(page, 20, true);
  await expect(controls.reset).toBeEnabled();

  await page.reload();

  await expectPreferences(page, 20, true);
  await expectStoredPreferences(page, 20, true);
  expect(gateway.requests).toEqual([]);
});

test("appearance supports Light, Dark and System and persists across reload", async ({
  page,
  gateway,
}) => {
  await page.emulateMedia({ colorScheme: "light" });
  await chooseTheme(page, "Dark");
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  await page.reload();
  await expect(themeRadio(page, "Dark")).toBeChecked();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  await chooseTheme(page, "Light");
  await expect(page.locator("html")).toHaveClass(/\blight\b/);

  await chooseTheme(page, "System");
  await expect(page.locator("html")).toHaveClass(/\blight\b/);

  await page.emulateMedia({ colorScheme: "dark" });
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  await expect(themeRadio(page, "System")).toBeChecked();
  expect(gateway.requests).toEqual([]);
});

test("workspace preferences synchronize in both directions across browser tabs", async ({
  page,
  context,
  gateway,
}) => {
  const other = await context.newPage();

  try {
    await other.goto("/settings");
    await expectPreferences(page, 10, false);
    await expectPreferences(other, 10, false);

    await preferences(page).pageSize.selectOption("50");
    await preferences(page).autoRefresh.check();
    await expectPreferences(other, 50, true);

    await preferences(other).pageSize.selectOption("20");
    await preferences(other).autoRefresh.uncheck();
    await expectPreferences(page, 20, false);

    await expectStoredPreferences(page, 20, false);
    expect(gateway.requests).toEqual([]);
  } finally {
    await other.close();
  }
});

test("restore defaults resets workspace preferences without resetting appearance", async ({
  page,
  gateway,
}) => {
  await chooseTheme(page, "Dark");
  await expectPreferences(page, 10, false);

  const controls = preferences(page);
  await controls.pageSize.selectOption("50");
  await controls.autoRefresh.check();
  await expectPreferences(page, 50, true);
  await expect(controls.reset).toBeEnabled();

  await controls.reset.click();

  await expectPreferences(page, 10, false);
  await expectStoredPreferences(page, 10, false);
  await expect(controls.reset).toBeDisabled();
  await expect(themeRadio(page, "Dark")).toBeChecked();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);

  await page.reload();
  await expectPreferences(page, 10, false);
  await expect(themeRadio(page, "Dark")).toBeChecked();
  await expect(page.locator("html")).toHaveClass(/\bdark\b/);
  expect(gateway.requests).toEqual([]);
});

test("platform metadata is not fabricated and is verified on demand", async ({
  page,
  gateway,
}) => {
  const region = platform(page);
  await expect(region.getByText("Not checked", { exact: true })).toBeVisible();
  await expect(region.getByText("Not verified", { exact: true })).toHaveCount(3);
  await expect(region.getByText("/api/kip", { exact: true })).toBeVisible();
  expect(gateway.requests).toEqual([]);

  gateway.setHealthResponse(healthyResponse);
  await checkConnection(page).click();

  await expectVerifiedPlatform(page);
  expect(gateway.requests).toEqual(["GET /api/kip/health"]);
});

for (const failure of [
  {
    name: "HTTP 503",
    response: { status: 503, body: { detail: "Test backend unavailable" } },
  },
  {
    name: "invalid response contract",
    response: { status: 200, body: { status: "ok", service: "Incomplete" } },
  },
] satisfies { name: string; response: HealthResponse }[]) {
  test(`failed platform verification clears previous metadata: ${failure.name}`, async ({
    page,
    gateway,
  }) => {
    gateway.setHealthResponse(healthyResponse);
    await checkConnection(page).click();
    await expectVerifiedPlatform(page);

    gateway.setHealthResponse(failure.response);
    await checkConnection(page).click();

    await expect.poll(() => gateway.requests.length).toBe(2);
    await expect(checkConnection(page)).toBeEnabled();

    const region = platform(page);
    await expect(region.getByText("Not verified", { exact: true })).toHaveCount(3);
    await expect(region.getByText("KIP Browser Test Service", { exact: true }))
      .toHaveCount(0);
    await expect(region.getByText("browser-test", { exact: true })).toHaveCount(0);
    await expect(region.getByText("Incomplete", { exact: true })).toHaveCount(0);

    expect(gateway.requests).toEqual([
      "GET /api/kip/health",
      "GET /api/kip/health",
    ]);
  });
}
