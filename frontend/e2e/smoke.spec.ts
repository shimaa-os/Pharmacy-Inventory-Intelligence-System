import { expect, test } from "@playwright/test";

import { strings } from "../src/lib/strings";

/**
 * Acceptance criterion 7 (plan section 9): login (in auth.setup.ts), the branch and product lists,
 * the stock view with the fresh, stale and unknown badges, an empty search result and an error
 * state. "Empty result" is the no-match search state; the pinned fixture itself is not empty.
 *
 * The fixture is pinned: profile fixture, seed 20260401, defective dataset, demo time. On that data
 * branch-01-01 has all three freshness states and the first product is "Dokeri".
 */
const BRANCH_NAME = "Synthetic Branch 01-01";
const FIRST_PRODUCT = "Dokeri";

test("shows the branches of the configured chain", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: strings.branches.title })).toBeVisible();
  await expect(page.getByText(BRANCH_NAME)).toBeVisible();
});

test("lists and searches products, including the empty result", async ({ page }) => {
  await page.goto("/products");

  await expect(page.getByRole("heading", { name: strings.products.title })).toBeVisible();
  await expect(page.getByRole("rowheader", { name: FIRST_PRODUCT })).toBeVisible();

  const search = page.getByLabel(strings.products.searchLabel);
  await search.fill(FIRST_PRODUCT);
  await page.getByRole("button", { name: strings.products.searchAction }).click();
  await expect(page.getByRole("rowheader", { name: FIRST_PRODUCT })).toBeVisible();

  await search.fill("no-such-product-in-the-fixture");
  await page.getByRole("button", { name: strings.products.searchAction }).click();
  await expect(page.getByText(strings.products.noMatch)).toBeVisible();
});

test("shows fresh, stale and unknown stock from the defective fixture", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: new RegExp(BRANCH_NAME) }).click();

  await expect(page).toHaveURL(/\/branches\/branch-01-01$/);
  await expect(page.getByRole("heading", { name: strings.stock.title })).toBeVisible();

  for (const label of [strings.freshness.fresh, strings.freshness.stale, strings.freshness.unknown]) {
    await expect(
      page.getByText(label, { exact: true }).first(),
      `no ${label} badge on branch-01-01 with the pinned fixture (profile fixture, seed 20260401)`,
    ).toBeVisible();
  }
});

test("shows the retryable error state and recovers", async ({ page }) => {
  await page.route("**/api/v1/branches/", async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ detail: "smoke test", code: "server_error" }),
    });
  });
  await page.goto("/");

  await expect(page.getByText(strings.common.loadError)).toBeVisible();
  await page.unroute("**/api/v1/branches/");
  await page.getByRole("button", { name: strings.common.retry }).click();

  await expect(page.getByText(BRANCH_NAME)).toBeVisible();
});
