import { test, expect, mapReady } from "./helpers";
import { join } from "path";

test("live map: layers load with freshness/state labels or an honest unavailable message", async ({ page, errors }) => {
  await page.goto("/map"); await mapReady(page);
  await expect(page.getByTestId("livemap")).toBeVisible();
  for (const l of ["aircraft", "alerts", "earthquakes"]) { const box = page.getByTestId(`live-${l}`); await expect(box).toBeVisible(); await expect(box).toContainText(/fetched|Unavailable|Zoom in/, { timeout: 60_000 }); }
  await expect(page.getByTestId("live-aircraft")).toContainText(/Live|Cached|Unavailable/i);
  expect(errors).toEqual([]);
});

test("live map: source outage is shown as unavailable, never as empty", async ({ page }) => {
  await page.route("**/api/live/aircraft*", r => r.fulfill({ status: 502, contentType: "application/json", body: JSON.stringify({ detail: "upstream down" }) }));
  await page.goto("/map"); await expect(page.getByTestId("live-aircraft")).toContainText(/Unavailable/, { timeout: 30_000 }); await expect(page.getByTestId("live-aircraft")).toContainText(/do not mean nothing is there/);
});

test("live map: investigate a live feature opens a sourced case", async ({ page }) => {
  await page.goto("/map"); await mapReady(page); await expect(page.getByTestId("live-earthquakes")).toContainText(/fetched/, { timeout: 60_000 }); await expect(page.getByTestId("live-aircraft")).toContainText(/fetched|Unavailable/, { timeout: 60_000 });
  await page.evaluate(() => { const m = (window as any).__gfmap; m.jumpTo({ center: [-120, 38], zoom: 4.2 }); });
  const pick = () => page.waitForFunction(() => { const m = (window as any).__gfmap; for (const id of ["gf-earthquakes-pt", "gf-aircraft-sym", "gf-buoys-pt", "gf-fires-pt"]) { const cv = m.getCanvas(), r = cv.getBoundingClientRect(); const fs = m.getLayer(id) ? m.queryRenderedFeatures({ layers: [id] }) : [];
    for (const f of fs) { const p = m.project(f.geometry.coordinates); if (p.x > r.width * 0.12 && p.x < r.width * 0.75 && p.y > r.height * 0.2 && p.y < r.height * 0.7) return { x: r.left + p.x, y: r.top + p.y }; } } return null; }, null, { timeout: 30_000, polling: 800 }).then(h => h.jsonValue() as Promise<{ x: number; y: number }>).catch(() => null);
  let selected = false, hit = await pick(); test.skip(!hit, "no live point feature is rendered at this moment (live data)");
  for (let attempt = 0; attempt < 3 && !selected; attempt++) {                       // live layers refresh underneath the cursor, so re-pick if a click misses
    await page.mouse.click(hit!.x, hit!.y); selected = await page.getByTestId("live-selected").isVisible({ timeout: 4000 }).catch(() => false); if (!selected) hit = (await pick()) || hit;
  }
  await expect(page.getByTestId("live-selected")).toBeVisible(); await page.getByTestId("live-investigate").click(); await expect(page.getByTestId("case-page")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("node").first()).toBeVisible();
});

test("sources page lists every adapter with licence, auth and a working health check", async ({ page }) => {
  await page.goto("/sources"); await expect(page.getByTestId("sources-table")).toBeVisible(); expect(await page.locator("[data-testid^='src-']").count()).toBeGreaterThanOrEqual(15);
  await expect(page.getByTestId("src-nws_alerts")).toContainText(/public domain/i); await expect(page.getByTestId("src-aisstream")).toContainText(/key/i);
  await page.getByRole("button", { name: /Check NOAA\/NWS Alerts API/ }).click(); await expect(page.getByTestId("src-nws_alerts")).toContainText(/✓|✗/, { timeout: 60_000 });
  await expect(page.getByText(/Credentials & manual steps/)).toBeVisible();
});

test("computer vision: upload JPEG gets annotated output + JSON; invalid file rejected", async ({ page }) => {
  await page.goto("/vision"); await page.getByTestId("cv-sample-1").click(); await expect(page.getByTestId("cv-result")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator("[data-testid=cv-result] img")).toBeVisible(); await expect(page.getByText(/Detector output/)).toBeVisible();
  await page.getByTestId("cv-file").setInputFiles({ name: "bad.jpg", mimeType: "image/jpeg", buffer: Buffer.from("not an image at all") }); await expect(page.getByText(/cannot decode|only JPEG and PNG/)).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("cv-file").setInputFiles({ name: "x.gif", mimeType: "image/gif", buffer: Buffer.concat([Buffer.from("GIF89a"), Buffer.alloc(100)]) }); await expect(page.getByText(/only JPEG and PNG/)).toBeVisible({ timeout: 30_000 });
});

test("settings: local-only runtime facts and backup", async ({ page }) => {
  await page.goto("/settings"); await expect(page.getByText(/127\.0\.0\.1/).first()).toBeVisible(); await page.getByTestId("backup").click(); await expect(page.getByText(/Saved data\/runtime\/backups/)).toBeVisible({ timeout: 30_000 });
});

test("domain hubs render with scenario launchers", async ({ page }) => {
  for (const [url, key] of [["/aviation", "aviation_weather"], ["/maritime", "maritime_weather"], ["/weather", "wildfire_exposure"], ["/population", "population_insights"], ["/electoral", "electoral_geography"], ["/infrastructure", "infrastructure_resilience"]]) { await page.goto(url); await expect(page.getByTestId(`dcard-${key}`)).toBeVisible(); }
});

test("live map: aircraft filters (altitude / airborne / text) change the visible set", async ({ page }) => {
  await page.goto("/map"); await mapReady(page); await expect(page.getByTestId("aircraft-filters")).toBeVisible({ timeout: 60_000 });
  const total = async () => Number(((await page.getByTestId("aircraft-filters").locator("legend").innerText()).match(/showing (\d+) of (\d+)/i) || [])[1]);
  const all = await total(); test.skip(all < 3, "too few live aircraft in view right now");
  await page.getByTestId("ac-q").fill("zzzzzz-no-such-callsign"); await expect.poll(total).toBe(0);
  await page.getByTestId("ac-q").fill(""); await expect.poll(total).toBe(all);
  await page.getByRole("button", { name: "On ground" }).click(); await expect.poll(total).toBeLessThan(all); await page.getByRole("button", { name: "All", exact: true }).click(); await expect.poll(total).toBe(all);
});

test("live map: AIS layer without a key says so honestly; NHC forecast layer is labelled forecast", async ({ page }) => {
  await page.goto("/weather"); await mapReady(page);
  const ais = page.getByTestId("live-ais"); await expect(ais).toHaveCount(0);                       // not offered on the weather hub
  await page.goto("/maritime"); await mapReady(page); await page.evaluate(() => (window as any).__gfmap.jumpTo({ center: [-76.1, 36.95], zoom: 8.2 }));
  await page.getByTestId("live-ais").locator("input[type=checkbox]").check();
  await expect(page.getByTestId("live-ais")).toContainText(/free API key|Unavailable/i, { timeout: 60_000 });
  await page.goto("/weather"); await mapReady(page); await page.getByTestId("live-storm_forecast").locator("input[type=checkbox]").check();
  await expect(page.getByTestId("live-storm_forecast")).toContainText(/FORECAST|Forecast|Unavailable|No active tropical/i, { timeout: 90_000 });
});
