import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

import { strings } from "../src/lib/strings";

/**
 * Signs in once and saves the session for the smoke tests. The precondition runs first so a wrong
 * dataset directory is reported as such, not as a freshness problem (plan section 4.3).
 */
const REPO_ROOT = path.resolve(__dirname, "..", "..");
const FIXTURE_DIR = path.resolve(
  REPO_ROOT,
  process.env.INVENTORY_DATA_DIR ?? path.join("synthetic_output", "fixture"),
);
const MANIFEST = path.join(FIXTURE_DIR, "manifest.json");
const STATE = path.join(__dirname, ".auth", "state.json");

function credentials(): { email: string; password: string } {
  const password = process.env.DEV_USER_PASSWORD;
  if (!password) {
    throw new Error(
      "DEV_USER_PASSWORD is required: it must be the password used by create_dev_user. " +
        "Set it in the environment before running the smoke test (never commit it).",
    );
  }
  return { email: process.env.DEV_USER_EMAIL ?? "dev@example.com", password };
}

test.beforeAll(() => {
  expect(
    fs.existsSync(MANIFEST),
    `The pinned fixture was not found at ${MANIFEST}. Generate it with: ` +
      "cd backend && uv run python manage.py generate_synthetic_data --profile fixture " +
      "--seed 20260401 --out ../synthetic_output/fixture",
  ).toBe(true);
  const manifest = JSON.parse(fs.readFileSync(MANIFEST, "utf8")) as {
    profile?: unknown;
    seed?: unknown;
  };
  expect(manifest.profile, "wrong dataset directory: not the fixture profile").toBe("fixture");
  expect(manifest.seed, "wrong dataset directory: not the pinned seed 20260401").toBe(20260401);
});

test("signs in with the development user", async ({ page }) => {
  const { email, password } = credentials();

  await page.goto("/login");
  await page.locator("form[data-hydrated='true']").waitFor();
  await page.getByLabel(strings.login.emailLabel).fill(email);
  await page.getByLabel(strings.login.passwordLabel).fill(password);
  await page.getByRole("button", { name: strings.login.submit }).click();

  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText(email)).toBeVisible();
  await expect(page.getByRole("heading", { name: strings.branches.title })).toBeVisible();

  fs.mkdirSync(path.dirname(STATE), { recursive: true });
  await page.context().storageState({ path: STATE });
});
