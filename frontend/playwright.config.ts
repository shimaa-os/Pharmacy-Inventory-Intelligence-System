import { defineConfig, devices } from "@playwright/test";

/**
 * The P3 smoke test (plan batch D, acceptance criterion 7). It runs against the pinned defective
 * fixture: `e2e/auth.setup.ts` checks the manifest and signs in, then `smoke.spec.ts` verifies the
 * views and the fresh, stale and unknown states.
 *
 * PostgreSQL must be migrated, the fixture generated and the development user created first; the
 * README section "Smoke test" lists the exact commands. `DEV_USER_PASSWORD` and `DJANGO_SECRET_KEY`
 * are required, and the repository's `backend/.venv` must exist. The two web servers are started
 * here, so `npm run test:e2e` only needs a reachable DATABASE_URL on top of those.
 */
const BACKEND_URL = "http://127.0.0.1:8000";
const BASE_URL = "http://127.0.0.1:3000";

export default defineConfig({
  testDir: "./e2e",
  // One worker keeps the smoke flow deterministic; the tests share one signed-in session.
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  // A smoke test that flakes on a cold CI runner should fail, not quietly pass on retry.
  retries: 0,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    {
      name: "chromium",
      testMatch: /.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], storageState: "e2e/.auth/state.json" },
      dependencies: ["setup"],
    },
  ],
  webServer: [
    {
      command: "node e2e/start-backend.mjs",
      url: `${BACKEND_URL}/api/v1/health/`,
      reuseExistingServer: !process.env.CI,
      stdout: "pipe",
      stderr: "pipe",
      timeout: 120_000,
    },
    {
      command: "npm run dev",
      url: `${BASE_URL}/login`,
      env: { BACKEND_URL },
      reuseExistingServer: !process.env.CI,
      stdout: "pipe",
      stderr: "pipe",
      timeout: 120_000,
    },
  ],
});
