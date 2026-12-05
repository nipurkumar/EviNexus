import { defineConfig, devices } from "@playwright/test";

const production = "http://127.0.0.1:3191";
const development = "http://127.0.0.1:3192";
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;

export default defineConfig({
  testDir: "./tests",
  workers: 2,
  use: {
    ...devices["Desktop Chrome"],
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    launchOptions: executablePath ? { executablePath } : {},
  },
  projects: [
    { name: "production", testMatch: ["smoke.spec.ts", "public-demo.spec.ts"], use: { baseURL: production } },
    { name: "development", testMatch: ["fixtures.spec.ts", "workbench.spec.ts"], use: { baseURL: development } },
  ],
  webServer: [
    { command: "npm run start -- --hostname 127.0.0.1 --port 3191", url: production,
      env: { EVINEXUS_DEV_FIXTURES: "1" } },
    { command: "npm run dev -- --hostname 127.0.0.1 --port 3192", url: development,
      env: { EVINEXUS_DEV_FIXTURES: "1" } },
  ],
});
