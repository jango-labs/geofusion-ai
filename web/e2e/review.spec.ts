// Release-readiness probe: per card, measures time-to-metrics, rendered map features per layer, console noise, narrative latency; screenshots to docs/screenshots/review.
import { test, expect, CARDS, mapReady } from "./helpers";
import { writeFileSync } from "fs";
const rows: any[] = [];
test.describe.configure({ mode: "serial" });
for (const [vw, vh] of [[1440, 900], [1280, 720]] as const)
for (const k of CARDS) test(`review ${k} @${vw}`, async ({ page, errors }) => {
  await page.setViewportSize({ width: vw, height: vh });
  const bad: string[] = []; page.on("response", r => { if (r.status() >= 400 && /\/api\//.test(r.url())) bad.push(`${r.status()} ${r.url().replace(/^.*\/api/, "/api")}`); });
  const t0 = Date.now(); await page.goto(`/run/${k}`); await expect(page.locator(".metric").first()).toBeVisible({ timeout: 60_000 }); const tMetrics = Date.now() - t0;
  let layers: any = null, tMap = null;
  if (k !== "computer_vision") { await mapReady(page); tMap = Date.now() - t0; await page.waitForTimeout(2500);
    layers = await page.evaluate(() => { const m = (window as any).__gfmap; const out: any = {}; for (const l of m.getStyle().layers) if (l.id.startsWith("gf-")) { const vis = m.getLayoutProperty(l.id, "visibility") !== "none"; out[l.id] = vis ? m.queryRenderedFeatures({ layers: [l.id] }).length : "hidden"; } out.land = m.queryRenderedFeatures({ layers: ["land"] }).length; return out; }); }
  const t1 = Date.now(); let narrative = "n/a"; try { await expect(page.getByTestId("narrative")).toContainText(/Local model is writing/, { timeout: 2000 }).catch(() => {}); await expect(page.locator("[data-testid=narrative] .ai-block, [data-testid=narrative] .banner")).toBeVisible({ timeout: 60_000 }); narrative = ((await page.locator("[data-testid=narrative] .ai-block p, [data-testid=narrative] .banner").first().innerText()) || "").slice(0, 140); } catch { narrative = "TIMEOUT"; }
  const tNar = Date.now() - t1;
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  await page.screenshot({ path: `../docs/screenshots/review/${k}-${vw}.png` });
  rows.push({ card: k, vw, tMetrics, tMap, tNarrativeAfterMetrics: tNar, narrative, layers, badApi: bad, errors: [...errors], overflow });
  writeFileSync("../logs/review-probe.json", JSON.stringify(rows, null, 1));
});
