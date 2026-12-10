/**
 * Starts Django for the Playwright smoke test with the pinned defective fixture (plan section 4.3).
 *
 * It deliberately does not run migrations, generate data or create the development user: those are
 * explicit setup steps in the README and CI, so a test run never changes the database behind the
 * developer's back.
 */
import { spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(HERE, "..", "..");
const BACKEND_DIR = path.join(REPO_ROOT, "backend");
const FIXTURE_DIR = path.resolve(
  REPO_ROOT,
  process.env.INVENTORY_DATA_DIR ?? path.join("synthetic_output", "fixture"),
);

const python =
  process.env.SMOKE_PYTHON ??
  path.join(BACKEND_DIR, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");

if (!fs.existsSync(python)) {
  console.error(
    `The backend virtualenv was not found at ${python}. Run "cd backend" and "uv sync" first, ` +
      "or set SMOKE_PYTHON to the Python executable of the virtualenv.",
  );
  process.exit(1);
}

const child = spawn(python, ["manage.py", "runserver", "127.0.0.1:8000", "--noreload"], {
  cwd: BACKEND_DIR,
  stdio: "inherit",
  env: {
    ...process.env,
    DJANGO_DEBUG: "true",
    PYTHONUNBUFFERED: "1",
    // The demo settings are explicit and pinned; nothing falls back silently (ADR-0013). These
    // values also override a developer's backend/.env, which Django reads on start-up.
    INVENTORY_DATA_DIR: FIXTURE_DIR,
    INVENTORY_CHAIN_ID: "chain-01",
    DEV_USER_CHAIN_ID: "chain-01",
    FRESHNESS_MODE: "demo",
    INVENTORY_DATASET: "defective",
    FRESHNESS_MAX_AGE_HOURS: "24",
    FRESHNESS_DEMO_EVALUATION_TIME: "2026-04-30T21:00:00Z",
    INVENTORY_FIXTURE_REFERENCE_TIME: "2026-05-05T21:00:00Z",
  },
});

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.on(signal, () => child.kill(signal));
}
child.on("exit", (code) => process.exit(code ?? 1));
