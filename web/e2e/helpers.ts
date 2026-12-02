import { expect, Page, test as base } from "@playwright/test";

export const CARDS = ["aviation_weather", "maritime_weather", "wildfire_exposure", "quake_infrastructure", "population_insights", "electoral_geography", "infrastructure_resilience", "computer_vision"];
export const test = base.extend<{ errors: string[] }>({
  errors: [async ({ page }, use) => {
    const errs: string[] = [];
    await page.addInitScript(() => { try { localStorage.setItem("gf_tour_done", "1"); } catch {} });
    page.on("pageerror", e => errs.push("pageerror: " + e.message));
    page.on("console", m => { if (m.type() === "error" && !/Failed to load resource|net::ERR|favicon|tile|403|404|\.png/.test(m.text())) errs.push("console: " + m.text()); });
    await use(errs);
  }, { auto: true }],
});
export { expect };
export async function mapReady(page: Page) { await page.waitForFunction(() => { const m = (window as any).__gfmap; return !!m && m.loaded() && m.isStyleLoaded(); }, null, { timeout: 30_000 }); }
export async function runCard(page: Page, key: string) { await page.goto(`/run/${key}`); await expect(page.getByTestId("result-title")).toBeVisible({ timeout: 60_000 }); }

export async function openLayers(page: Page) { const d = page.locator(".layerbox details").first(); if (!(await d.evaluate(e => (e as HTMLDetailsElement).open))) await d.locator("summary").click(); }
