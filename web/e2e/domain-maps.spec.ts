import { test, expect, mapReady } from "./helpers";
import type { Page } from "@playwright/test";

const DOMAINS = [["aviation", "Aviation"], ["maritime", "Maritime"], ["weather", "Weather & Hazards"], ["population", "Population"], ["electoral", "Electoral Geography"], ["infrastructure", "Infrastructure"]] as const;
const idle = async (page: Page) => { await mapReady(page); await page.evaluate(() => (window as any).__gfmap.triggerRepaint()); await page.waitForFunction(() => { const m = (window as any).__gfmap; return m.loaded() && !m.isMoving(); }, null, { timeout: 30_000 }); await page.waitForTimeout(600); };
const rendered = (page: Page, layer: string) => page.evaluate((l) => { const m = (window as any).__gfmap; return m.getLayer(l) ? m.queryRenderedFeatures({ layers: [l] }).length : -1; }, layer);
const srcCount = (page: Page, src: string) => page.evaluate((s) => (window as any).__gfmap.querySourceFeatures(s).length, src);
const geom = (page: Page) => page.evaluate(() => { const m = document.querySelector(".mapbox")!.getBoundingClientRect(), p = document.querySelector("[data-testid=dw-panel], .dw-body .panelcol")!.getBoundingClientRect(); return { top: m.top, bottom: m.bottom, left: m.left, w: m.width, h: m.height, pw: p.width, vh: window.innerHeight, vw: window.innerWidth, docH: document.documentElement.scrollHeight }; });

for (const [w, h] of [[1440, 900], [1280, 800]] as const) {
  test(`map-first layout at ${w}x${h}: map visible above the fold and 65–75 % of the workspace on every domain page`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h });
    for (const [d, title] of DOMAINS) {
      await page.goto(`/${d}`); await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible(); await mapReady(page);
      const g = await geom(page); const ratio = g.w / (g.w + g.pw);
      expect(g.top, `${d} map top`).toBeLessThan(h * 0.22); expect(g.bottom, `${d} map bottom inside viewport`).toBeLessThanOrEqual(h + 1); expect(g.h, `${d} map height`).toBeGreaterThan(h * 0.6);
      expect(ratio, `${d} map share ${ratio.toFixed(2)}`).toBeGreaterThanOrEqual(0.64); expect(ratio).toBeLessThanOrEqual(0.76);
      expect(g.docH, `${d} no page-level scrolling`).toBeLessThanOrEqual(h + 2);
      await expect(page.getByTestId("dw-status")).toBeVisible(); await expect(page.getByRole("link", { name: /Run scenario/ }).first()).toBeVisible();
    }
  });
}

test("population: actual census tract geography is drawn, coloured by the chosen measure, with legend, tooltip, click-to-inspect and honest resolution labels", async ({ page }) => {
  await page.goto("/population"); await idle(page);
  await expect(page.getByTestId("count-tracts")).toHaveText("544"); await expect.poll(() => rendered(page, "gf-tracts-fill")).toBeGreaterThan(100);
  expect(await srcCount(page, "gf-tracts")).toBeGreaterThan(300);
  const col = async () => JSON.stringify(await page.evaluate(() => (window as any).__gfmap.getPaintProperty("gf-tracts-fill", "fill-color")));
  const c0 = await col(); expect(c0).toContain("density_per_km2"); await expect(page.getByTestId("legend-tracts")).toContainText(/0 – 250/); await expect(page.getByTestId("legend-tracts")).toContainText(/no data \(\d+ areas/);
  await page.getByTestId("measure-select").selectOption("svi_rpl_themes"); await expect.poll(col).toContain("svi_rpl_themes"); await expect(page.getByTestId("legend-tracts")).toContainText(/th pct/);
  await page.getByTestId("measure-select").selectOption("svi_ep_age65"); await expect.poll(col).toContain("svi_ep_age65"); await expect(page.getByTestId("legend-tracts")).toContainText("%");
  // thematic colouring is meaningful: tracts get different fill colours
  await expect.poll(() => rendered(page, "gf-tracts-fill")).toBeGreaterThan(100);
  const distinct = await page.evaluate(() => { const m = (window as any).__gfmap; const fs = m.queryRenderedFeatures({ layers: ["gf-tracts-fill"] }); return new Set(fs.map((f: any) => f.properties.svi_ep_age65 === null ? "n" : Math.floor(f.properties.svi_ep_age65 / 7))).size; }); expect(distinct).toBeGreaterThan(3);
  // county layer: boundaries only, labelled as such (never as tract data)
  await expect(page.getByTestId("layer-counties")).toContainText(/boundaries only/i); await expect(page.getByTestId("layer-counties")).toContainText(/No county statistics/);
  await expect(page.getByTestId("layer-tracts")).toContainText(/Census tract \(2020 geography\)/); await expect(page.getByTestId("layer-tracts")).toContainText(/Block-group and block geometry are not/);
  // hover tooltip + click
  const pt = await page.evaluate(() => { const m = (window as any).__gfmap; const r = m.getCanvas().getBoundingClientRect(); const fs = m.queryRenderedFeatures({ layers: ["gf-tracts-fill"] }).filter((f: any) => typeof f.properties.pop_2020 === "number"); for (const f of fs) { const c = f.geometry.type === "Polygon" ? f.geometry.coordinates[0][0] : null; } const best = fs.map((f: any) => { const b = f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : f.geometry.coordinates[0][0]; const cx = b.reduce((a: number, p: number[]) => a + p[0], 0) / b.length, cy = b.reduce((a: number, p: number[]) => a + p[1], 0) / b.length; const p = m.project([cx, cy]); return { x: r.left + p.x, y: r.top + p.y, id: f.properties._id, ok: p.x > 40 && p.x < r.width - 40 && p.y > 40 && p.y < r.height - 40 }; }).filter((q: any) => q.ok); return best[Math.floor(best.length / 2)]; });
  await page.mouse.move(pt.x, pt.y); await expect(page.locator(".gf-tip")).toBeVisible({ timeout: 10_000 }); await expect(page.locator(".gf-tip")).toContainText(/Population \(2020\)/); await expect(page.locator(".gf-tip")).toContainText(/historical/);
  await page.mouse.click(pt.x, pt.y); await expect(page.getByTestId("selected-title")).toContainText(/tract/i); await expect(page.getByTestId("selected-feature")).toContainText("Population (2020)");
  await expect(page.getByTestId("selected-source")).toContainText(/Census/); await expect(page.getByTestId("selected-source")).toContainText(/Census tract/);
  // search + zoom to feature
  await page.getByTestId("geo-search").fill("Census Tract 208"); await expect(page.getByTestId("geo-hit").first()).toBeVisible(); await page.getByTestId("geo-hit").first().click(); await expect(page.getByTestId("selected-title")).toContainText("Tract 208");
  // layer toggle really hides the layer
  await page.getByTestId("toggle-tracts").uncheck(); await expect.poll(() => rendered(page, "gf-tracts-fill")).toBe(-1); await page.getByTestId("toggle-tracts").check(); await expect.poll(() => rendered(page, "gf-tracts-fill")).toBeGreaterThan(0);
});

test("electoral geography: congressional districts, voting districts and counties are drawn; measures are census counts; no election results are shown or implied", async ({ page }) => {
  await page.goto("/electoral"); await idle(page);
  await expect(page.getByTestId("count-vtd")).toHaveText("510"); await expect(page.getByTestId("count-cd118")).toHaveText("11"); await expect(page.getByTestId("count-counties")).toHaveText("133");
  await expect.poll(() => rendered(page, "gf-vtd-fill")).toBeGreaterThan(100); expect(await srcCount(page, "gf-cd118")).toBeGreaterThan(5); expect(await srcCount(page, "gf-counties")).toBeGreaterThan(50);
  await expect(page.getByTestId("layer-vtd")).toContainText(/2020 Census voting district/); await expect(page.getByTestId("layer-cd118")).toContainText(/boundaries only/i); await expect(page.getByTestId("legend-cd118")).toContainText("District 1");
  await expect(page.getByTestId("unavailable")).toContainText(/Election results/); await expect(page.getByTestId("unavailable")).toContainText(/Precinct boundaries/);
  const txt = await page.locator("body").innerText(); expect(txt).not.toMatch(/\b(Democrat|Republican|winner|won by|margin of victory|party affiliation)\b/i);
  const col = () => page.evaluate(() => JSON.stringify((window as any).__gfmap.getPaintProperty("gf-vtd-fill", "fill-color"))); expect(await col()).toContain("vap_2020");
  await page.getByTestId("measure-select").selectOption("vap_share"); await expect.poll(col).toContain("vap_share"); await expect(page.getByTestId("legend-vtd")).toContainText("%");
  // hover + click a VTD
  await expect.poll(() => rendered(page, "gf-vtd-fill")).toBeGreaterThan(100);
  const pt = await page.evaluate(() => { const m = (window as any).__gfmap; const r = m.getCanvas().getBoundingClientRect(); const fs = m.queryRenderedFeatures({ layers: ["gf-vtd-fill"] }); const out = fs.map((f: any) => { const b = f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : f.geometry.coordinates[0][0]; const cx = b.reduce((a: number, p: number[]) => a + p[0], 0) / b.length, cy = b.reduce((a: number, p: number[]) => a + p[1], 0) / b.length; const p = m.project([cx, cy]); return { x: r.left + p.x, y: r.top + p.y, ok: p.x > 40 && p.x < r.width - 40 && p.y > 40 && p.y < r.height - 40 }; }).filter((q: any) => q.ok); return out[Math.floor(out.length / 2)]; });
  await page.mouse.move(pt.x, pt.y); await expect(page.locator(".gf-tip")).toContainText(/Voting-age pop/); await page.mouse.click(pt.x, pt.y); await expect(page.getByTestId("selected-feature")).toContainText("Voting-age population (18+)"); await expect(page.getByTestId("selected-source")).toContainText(/voting district/i);
  // boundary visibility controls
  for (const l of ["vtd", "cd118", "counties"]) { const id = `gf-${l}-${l === "cd118" || l === "vtd" ? "fill" : "line"}`; await page.getByTestId(`toggle-${l}`).uncheck(); await expect.poll(() => page.evaluate((x) => !!(window as any).__gfmap.getLayer(x), id)).toBe(false); await page.getByTestId(`toggle-${l}`).check(); await expect.poll(() => page.evaluate((x) => !!(window as any).__gfmap.getLayer(x), id)).toBe(true); }
});

test("infrastructure: geolocated hospitals and airports (clustered), flood and shaking overlays, filters, search, study-area jumps, and honest gaps for energy/broadband", async ({ page }) => {
  await page.goto("/infrastructure"); await idle(page);
  await expect(page.getByTestId("count-hospitals")).toHaveText("82"); await expect(page.getByTestId("count-airports")).toHaveText("18"); await expect(page.getByTestId("count-nfhl")).toHaveText(/9,1\d\d/);
  await expect.poll(async () => (await rendered(page, "gf-hospitals-sym")) + (await rendered(page, "gf-hospitals-cl")), { timeout: 20_000 }).toBeGreaterThan(3);      // hospitals (or their clusters) are drawn at the Hampton Roads view
  await expect(page.getByTestId("unavailable")).toContainText(/Energy infrastructure/); await expect(page.getByTestId("unavailable")).toContainText(/Broadband/); await expect(page.getByTestId("unavailable")).toContainText(/EIA/);
  // filters change the data really drawn
  await page.getByLabel("Emergency services").selectOption("Yes"); await expect(page.getByTestId("count-hospitals")).not.toHaveText("82"); const n1 = Number((await page.getByTestId("count-hospitals").innerText()).replace(/,/g, "")); expect(n1).toBeLessThan(82); expect(n1).toBeGreaterThan(20);
  await page.getByLabel("Emergency services").selectOption("any"); await expect(page.getByTestId("count-hospitals")).toHaveText("82");
  // search → select → details with address and source
  await page.getByTestId("geo-search").fill("sentara"); await expect(page.getByTestId("geo-hit").first()).toBeVisible(); await page.getByTestId("geo-hit").first().click();
  await expect(page.getByTestId("selected-feature")).toContainText(/Address/); await expect(page.getByTestId("selected-feature")).toContainText(/CMS facility ID/); await expect(page.getByTestId("selected-source")).toContainText(/CMS/); await expect(page.getByTestId("selected-source")).toContainText(/geocoded|Geocoder/i);
  // study-area jump to the SF Bay area shows its facilities as separate features
  await page.getByTestId("region-San-Francisco-Bay-Area").click(); await page.waitForFunction(() => { const m = (window as any).__gfmap; return !m.isMoving(); }); await page.waitForTimeout(1200);
  await expect.poll(async () => (await rendered(page, "gf-hospitals-sym")) + (await rendered(page, "gf-hospitals-cl")), { timeout: 15_000 }).toBeGreaterThan(3);
  // hazard overlays: off by default, drawn when switched on
  await page.getByTestId("toggle-shakemap").check(); await expect.poll(() => srcCount(page, "gf-shakemap")).toBeGreaterThan(5);
  await page.getByTestId("region-Hampton-Roads").click(); await page.waitForTimeout(1500); await page.getByTestId("toggle-nfhl").check(); await page.evaluate(() => (window as any).__gfmap.jumpTo({ center: [-76.2, 36.85], zoom: 10.5 })); await page.waitForTimeout(1200);
  await expect.poll(() => rendered(page, "gf-nfhl-fill"), { timeout: 20_000 }).toBeGreaterThan(20); await expect(page.getByTestId("layer-nfhl")).toContainText(/not a forecast/);
});

test("no layer disappears when the basemap changes, and the map resizes when the panel is collapsed", async ({ page }) => {
  await page.goto("/population"); await idle(page);
  const ids = () => page.evaluate(() => (window as any).__gfmap.getStyle().layers.map((l: any) => l.id).filter((i: string) => i.startsWith("gf-")));
  const before = await ids(); const rb = await rendered(page, "gf-tracts-fill"); expect(rb).toBeGreaterThan(100);
  for (const b of ["USGS", "OSM", "Offline"]) { await page.getByRole("group", { name: "Basemap" }).getByRole("button", { name: b, exact: true }).click(); await page.waitForTimeout(1200); expect(await ids()).toEqual(before); await page.evaluate(() => (window as any).__gfmap.triggerRepaint()); await expect.poll(() => rendered(page, "gf-tracts-fill")).toBeGreaterThan(100); }
  const g0 = await geom(page); await page.getByTestId("dw-collapse").click(); await page.waitForTimeout(800);
  const g1 = await geom(page); expect(g1.w).toBeGreaterThan(g0.w * 1.3); await expect(page.getByTestId("dw-panel")).toBeHidden();
  const cv = await page.evaluate(() => { const m = (window as any).__gfmap; return { cw: m.getCanvas().clientWidth, bw: document.querySelector(".mapbox")!.getBoundingClientRect().width }; }); expect(Math.abs(cv.cw - cv.bw)).toBeLessThan(3);      // canvas follows the container
  await expect.poll(() => rendered(page, "gf-tracts-fill")).toBeGreaterThan(100);
  await page.getByTestId("dw-collapse").click(); await page.waitForTimeout(800); const g2 = await geom(page); expect(Math.abs(g2.w - g0.w)).toBeLessThan(4); await expect(page.getByTestId("dw-panel")).toBeVisible();
  await page.getByTestId("dw-info").click(); await expect(page.getByTestId("about-panel")).toHaveAttribute("open", ""); await expect(page.getByTestId("about-panel")).toContainText(/Census/);
});

test("aviation, maritime and weather pages keep their live layers inside the map-first layout", async ({ page }) => {
  await page.goto("/aviation"); await mapReady(page); await expect(page.getByTestId("to-live-aviation-page")).toBeVisible(); await expect(page.getByTestId("live-aircraft")).toBeVisible(); await expect(page.getByTestId("live-alerts")).toBeVisible(); await expect(page.getByTestId("dw-status")).toContainText(/Aircraft|Alerts|NWS/, { timeout: 60_000 });
  await page.goto("/maritime"); await mapReady(page); await expect(page.getByTestId("live-ais")).toBeVisible(); await expect(page.getByTestId("live-buoys")).toBeVisible();
  await page.goto("/weather"); await mapReady(page); await expect(page.getByTestId("live-alerts")).toBeVisible(); await expect(page.getByTestId("live-earthquakes")).toBeVisible();
  await page.getByTestId("dw-info").click(); await expect(page.getByTestId("about-panel")).toHaveAttribute("open", "");
});

test("screenshots of the corrected layouts", async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  const snap = async (path: string, name: string) => { await page.goto(path); await idle(page); await page.waitForTimeout(2500); await page.screenshot({ path: `../docs/screenshots/map-first/${name}.png` }); };
  await snap("/aviation", "aviation-1440x900"); await snap("/population", "population-1440x900"); await snap("/electoral", "electoral-1440x900"); await snap("/infrastructure", "infrastructure-1440x900");
  await snap("/maritime", "maritime-1440x900"); await snap("/weather", "weather-1440x900");
  await page.setViewportSize({ width: 1280, height: 800 }); await snap("/population", "population-1280x800"); await snap("/infrastructure", "infrastructure-1280x800");
});
