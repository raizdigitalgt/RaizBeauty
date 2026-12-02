import { randomBytes, randomUUID } from "node:crypto";
import { defineConfig } from "@playwright/test";

const python =
  process.env.RAIZ_TEST_PYTHON ??
  (process.platform === "win32"
    ? "../.venv/Scripts/python.exe"
    : "../.venv/bin/python");
const runId = process.env.RAIZ_E2E_ID ?? randomUUID();
const password =
  process.env.RAIZ_E2E_PASSWORD ?? randomBytes(24).toString("hex");
process.env.RAIZ_E2E_ID = runId;
process.env.RAIZ_E2E_PASSWORD = password;

export default defineConfig({
  testDir: "./tests",
  reporter: [["list"], ["html", { open: "never" }]],
  workers: 1,
  timeout: 45_000,
  use: {
    baseURL: "http://localhost:3101",
    trace: "retain-on-failure",
    launchOptions: { executablePath: process.env.RAIZ_BROWSER },
  },
  webServer: [
    {
      command: '"' + python + '" -m scripts.e2e_server',
      cwd: "../backend",
      url: "http://127.0.0.1:8101/api/v1/ready",
      env: {
        ENVIRONMENT: "testing",
        DATABASE_URL: "sqlite:///var/e2e/" + runId + ".sqlite3",
        SECRET_KEY: randomBytes(48).toString("hex"),
        APP_ORIGIN: "http://localhost:3101",
        RAIZ_E2E_PASSWORD: password,
        TEST_MAILBOX: "var/e2e-mail/" + runId,
        BACKUP_DIR: "var/e2e-backups/" + runId,
      },
    },
    {
      command:
        "node node_modules/next/dist/bin/next dev --hostname localhost --port 3101",
      url: "http://localhost:3101/acceso",
      env: {
        API_BASE_URL: "http://127.0.0.1:8101",
        RAIZ_E2E_DIST: "1",
        NEXT_TELEMETRY_DISABLED: "1",
      },
    },
  ],
});
