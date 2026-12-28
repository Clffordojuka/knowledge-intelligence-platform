import { expect, test } from "@playwright/test";

test("Settings renders without contacting the backend", async ({
  page,
  context,
}) => {
  const apiRequests: string[] = [];
  const pageErrors: string[] = [];

  await context.route("**/api/kip/**", async (route) => {
    apiRequests.push(route.request().url());
    await route.abort("blockedbyclient");
  });

  page.on("pageerror", (error) => {
    pageErrors.push(error.message);
  });

  const response = await page.goto("/settings");

  expect(response?.status()).toBe(200);

  await expect(
    page.getByRole("heading", {
      name: "Settings",
      exact: true,
    }),
  ).toBeVisible();

  for (const section of [
    "Appearance",
    "Workspace preferences",
    "Platform information",
    "Restore defaults",
  ]) {
    await expect(
      page.getByText(section, { exact: true }).first(),
    ).toBeVisible();
  }

  await expect(
    page.getByRole("button", { name: "Check connection" }),
  ).toBeVisible();

  expect(apiRequests).toEqual([]);
  expect(pageErrors).toEqual([]);
});
