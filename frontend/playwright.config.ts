import { defineConfig, devices } from "@playwright/test";

/**
 * The P3 smoke test (plan batch D, acceptance criterion 7). It runs against the pinned defective
 * fixture: `e2e/auth.setup.ts` checks the manifest and signs in, then `smoke.spec.ts` verifies the
 * views and the fresh, stale and unknown states.
 *
 * PostgreSQL must be migrated, the fixture generated and the development user created first; the
 * README section "Smoke test" lists the exact commands. The two web servers are started here, so
 * `npm run test:e2e` only needs a reachable DATABASE_URL and DJANGO_SECRET_KEY.
 */
const BACKEND_URL = process.env.SMOKE_BACKEND_URL ?? "http://127.0.0.1:8000";
const BASE_URL = process.env.SMOKE_BASE_URL ?? "http://127.0.0.1:3000";

export default defineConfig({
  testDir: "./e2e",
  // One worker keeps the smoke flow deterministic; the tests share one signed-in session.
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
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
      timeout: 120_000,
    },
    {
      command: "npm run dev",
      url: `${BASE_URL}/login`,
      env: { BACKEND_URL },
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
});
