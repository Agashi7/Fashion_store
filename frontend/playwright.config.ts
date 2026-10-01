import { defineConfig, devices } from "@playwright/test";

// End-to-end specs run against a LIVE stack: the frontend plus a backend
// seeded by `python -m scripts.e2e_seed` (see e2e/README.md). They place real
// orders, so point them at a throwaway database, never real data.
const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:3000";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL,
    trace: "retain-on-failure",
    // Honours a CI/sandbox-provided Chromium instead of downloading one.
    launchOptions: process.env.E2E_CHROMIUM_PATH ? { executablePath: process.env.E2E_CHROMIUM_PATH } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
