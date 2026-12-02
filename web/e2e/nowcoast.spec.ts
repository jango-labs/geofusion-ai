import { test, expect, runCard, mapReady } from "./helpers";

const openNc = async (page: any) => { await page.getByTestId("nowcoast").locator("summary").click(); await expect(page.getByTestId("nc-radar")).toBeVisible({ timeout: 30_000 }); };

test("aviation: nowCOAST radar overlay loads real tiles with a frame timestamp, context note and attribution", async ({ page }) => {
  await runCard(page, "aviation_weather"); await mapReady(page); await openNc(page);
  await expect(page.getByTestId("nowcoast")).toContainText(/Live service · \d+\/5 layers advertised/); await expect(page.getByTestId("nowcoast")).toContainText(/not necessarily the moment of the cached snapshot/);
  await page.getByTestId("nc-radar").locator("input[type=checkbox]").check();
  await expect(page.getByTestId("nc-radar")).toContainText(/frame 20\d\d-\d\d-\d\d \d\d:\d\dZ/);
  await expect.poll(() => page.evaluate(() => !!(window as any).__gfmap.getLayer("nc-radar")), { timeout: 15_000 }).toBeTruthy();
  await expect.poll(() => page.evaluate(() => (window as any).__gfmap.isSourceLoaded("nc-radar")), { timeout: 30_000 }).toBeTruthy();
  await expect(page.getByTestId("nc-radar")).not.toContainText("tiles failed");
  // overlay sits beneath the analysis layers
  const order = await page.evaluate(() => (window as any).__gfmap.getStyle().layers.map((l: any) => l.id)); expect(order.indexOf("nc-radar")).toBeLessThan(order.findIndex((i: string) => i.startsWith("gf-")));
  await expect(page.getByTestId("nowcoast")).toContainText(/NOAA\/NOS nowCOAST — public domain/); await expect(page.getByTestId("nowcoast")).toContainText(/curated layers are supported/);
  await page.getByTestId("nc-radar").locator("input[type=checkbox]").uncheck(); await expect.poll(() => page.evaluate(() => !!(window as any).__gfmap.getLayer("nc-radar"))).toBeFalsy();
});

test("maritime: warnings + satellite overlays, with the historical-date caveat", async ({ page }) => {
  await runCard(page, "maritime_weather"); await mapReady(page); await openNc(page);
  await expect(page.getByTestId("nowcoast")).toContainText(/CURRENT conditions from NOAA\. They do not depict this scenario's historical date/);
  await page.getByTestId("nc-warnings").locator("input[type=checkbox]").check(); await expect(page.getByTestId("nc-warnings")).toContainText(/no frame time advertised/);
  await page.getByTestId("nc-goes_ir").locator("input[type=checkbox]").check(); await expect(page.getByTestId("nc-goes_ir")).toContainText(/frame 20\d\d/);
  await expect.poll(() => page.evaluate(() => [!!(window as any).__gfmap.getLayer("nc-warnings"), !!(window as any).__gfmap.getLayer("nc-goes_ir")])).toEqual([true, true]);
  // stepping back through frames changes the requested frame time
  const before = await page.getByTestId("nc-goes_ir").innerText(); await page.getByRole("slider", { name: /frame/ }).first().fill("0"); await expect.poll(async () => page.getByTestId("nc-goes_ir").innerText()).not.toBe(before);
});

test("nowCOAST outage is shown as unavailable and overlays stay off", async ({ page }) => {
  await page.route("**/api/nowcoast/layers", r => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ state: "unavailable", error: "ConnectError", retrieved_at: new Date().toISOString(), stale_cache_age_min: null, supported_note: "", source: { license: "", docs: "" }, layers: ["radar", "goes_ir", "goes_vis", "warnings", "lightning"].map(id => ({ id, title: id, group: "x", note: "", time_enabled: false, available: false, latest_frame: null, frames: [], age_min: null, stale: false, problem: "service unreachable", tile_template: "", tile_template_untimed: "" })) }) }));
  await runCard(page, "aviation_weather"); await mapReady(page); await page.getByTestId("nowcoast").locator("summary").click();
  await expect(page.getByTestId("nowcoast")).toContainText(/nowCOAST unavailable \(ConnectError\)/); await expect(page.getByTestId("nc-radar").locator("input[type=checkbox]")).toBeDisabled();
});

test("nowCOAST tile failures are surfaced, not hidden", async ({ page }) => {
  await page.route(/nowcoast\.noaa\.gov\/geoserver\/ows\?.*GetMap/, r => r.abort());
  await runCard(page, "aviation_weather"); await mapReady(page); await openNc(page); await page.getByTestId("nc-radar").locator("input[type=checkbox]").check();
  await expect(page.getByTestId("nc-radar")).toContainText("tiles failed", { timeout: 30_000 });
});

test("live map offers the same curated nowCOAST layers", async ({ page }) => {
  await page.goto("/map"); await mapReady(page); await page.getByTestId("nowcoast").locator("summary").click(); await expect(page.getByTestId("nc-lightning")).toBeVisible({ timeout: 30_000 }); await expect(page.getByTestId("nc-sst")).toBeVisible();
});

test("nowCOAST API: curated layers only, real frame times", async ({ request }) => {
  const d = await (await request.get("/api/nowcoast/layers")).json(); expect(d.layers.map((l: any) => l.id).sort()).toEqual(["goes_ir", "goes_vis", "lightning", "radar", "sst", "warnings"]);
  const radar = d.layers.find((l: any) => l.id === "radar"); expect(["live", "cached"]).toContain(d.state); if (d.state === "live") { expect(radar.available).toBeTruthy(); expect(radar.latest_frame).toMatch(/^20\d\d-/); expect(radar.age_min).toBeLessThan(180); }
});
