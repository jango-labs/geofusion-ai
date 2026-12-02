import { defineConfig } from "@playwright/test";
import { existsSync, readdirSync } from "fs";
import { homedir } from "os";
import { join } from "path";

// Uses an already-installed headless Chromium (read-only; nothing is downloaded or modified). Override with GEOFUSION_CHROMIUM.
function chromium(): string | undefined {
  if (process.env.GEOFUSION_CHROMIUM) return process.env.GEOFUSION_CHROMIUM;
  const base = join(homedir(), "Library/Caches/ms-playwright");
  if (!existsSync(base)) return undefined;
  for (const d of readdirSync(base).filter(x => x.startsWith("chromium_headless_shell")).sort().reverse()) {
    const p = join(base, d, "chrome-headless-shell-mac-arm64/chrome-headless-shell");
    if (existsSync(p)) return p;
  }
}
export default defineConfig({
  testDir: "./e2e", timeout: 120_000, expect: { timeout: 30_000 }, fullyParallel: false, workers: 1, retries: 0, reporter: [["list"], ["json", { outputFile: "../logs/e2e-results.json" }]],
  use: { baseURL: process.env.GEOFUSION_UI_URL || "http://127.0.0.1:8851", viewport: { width: 1440, height: 900 }, screenshot: "only-on-failure", trace: "off",
    launchOptions: { executablePath: chromium(), args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] } },
});
