import { defineConfig } from "@playwright/test";

const runId = process.env.KIP_FULL_STACK_RUN_ID ?? "";
const configuredOrigin = process.env.KIP_FULL_STACK_FRONTEND_ORIGIN ?? "";

if (!/^[0-9a-f]{16}$/.test(runId)) {
  throw new Error("Run the full-stack suite using the isolated backend runner.");
}

const url = new URL(configuredOrigin);
if (
  url.protocol !== "http:" ||
  url.hostname !== "127.0.0.1" ||
  !url.port ||
  Number(url.port) < 1024 ||
  url.username ||
  url.password ||
  url.pathname !== "/" ||
  url.search ||
  url.hash
) {
  throw new Error("Full-stack test frontend must be on a dedicated loopback origin.");
}

export default defineConfig({
  testDir: "./e2e/full-stack",
  testMatch: "**/*.e2e.ts",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: "list",
  outputDir: "./test-results/full-stack",
  use: {
    baseURL: url.origin,
    browserName: "chromium",
    headless: true,
    viewport: { width: 1440, height: 900 },
    serviceWorkers: "block",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  // No webServer: the Python runner owns both live servers and their cleanup.
});
