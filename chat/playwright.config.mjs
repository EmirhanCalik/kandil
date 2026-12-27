import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

// tools/e2e.mjs runs several parts at the same time: each one has its own app, ports and data.
const part = Number(process.env.E2E_PART ?? 0);
const port = 18190 + 3 * part;
const data = fileURLToPath(new URL(`e2e/.data/${part}`, import.meta.url)).replaceAll("\\", "/");
process.env.E2E_DATA = data;
mkdirSync(data, { recursive: true });
writeFileSync(`${data}/settings.json`, readFileSync(new URL("e2e/settings.json", import.meta.url), "utf8")
  .replaceAll("{root}/chat/e2e/.data", data)
  .replace(/1819[0-2]/g, (n) => String(Number(n) + 3 * part)));

export default defineConfig({
  testDir: "e2e",
  outputDir: `test-results/${part}`,
  workers: 1,                       // one model, one answer at a time
  fullyParallel: true,              // so that --shard splits the one file
  timeout: 20_000,
  expect: { timeout: 7000 },
  reporter: "list",
  use: { baseURL: `http://127.0.0.1:${port}`, channel: "chrome", viewport: { width: 1180, height: 800 }, colorScheme: "light",
    permissions: ["clipboard-read", "clipboard-write"], trace: "retain-on-failure" },
  webServer: {
    command: `"../venv/Scripts/python.exe" -X utf8 app.py --no-window --settings "${data}/settings.json"`,
    port,
    reuseExistingServer: false,
  },
});
