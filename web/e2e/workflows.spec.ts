import { test, expect, runCard, mapReady, openLayers } from "./helpers";

test.beforeEach(async ({ request }) => {      // leave no E2E leftovers in the real library
  const qs = await (await request.get("/api/queries?q=E2E")).json();
  for (const q of qs) if (!q.is_system && String(q.title).startsWith("E2E")) await request.delete(`/api/queries/${q.id}`);
});

test("natural-language ask: routed to an approved analysis; out-of-scope refused", async ({ page }) => {
  await page.goto("/"); await page.getByTestId("ask-input").fill("How many people live within 10 km of the fires?"); await page.getByTestId("ask-go").click();
  await expect(page.getByTestId("intent")).toContainText("Wildfire", { timeout: 60_000 }); await expect(page.getByTestId("intent")).toContainText("buffer_km"); await expect(page.getByTestId("workspace")).toBeVisible();
  await expect(page.locator(".metric", { hasText: "10 km buffer area" })).toBeVisible();
  await page.goto("/ask?q=" + encodeURIComponent("what is the price of bitcoin")); await expect(page.getByTestId("ask-unsupported")).toBeVisible({ timeout: 60_000 });
});

test("modify query → rerun changes results → Save As → library CRUD and rerun", async ({ page, errors }) => {
  await runCard(page, "wildfire_exposure");
  const before = await page.getByTestId("metric-buffer_area").locator(".v").innerText();
  await page.getByTestId("modify").click(); const input = page.getByTestId("mod-panel").locator("input[type=number]").first(); await input.fill("12");
  await page.getByTestId("rerun").click(); await expect(page.getByTestId("metric-buffer_area").locator(".v")).not.toHaveText(before, { timeout: 60_000 });
  await expect(page.getByTestId("metric-buffer_area").locator(".l")).toContainText("12 km");
  page.once("dialog", d => d.accept("E2E wildfire 12 km")); await page.getByTestId("saveas").click();
  const rowOf = (t: string) => page.locator("article[data-testid=q-row]", { has: page.getByRole("heading", { name: t, exact: true }) });
  await page.goto("/queries"); const row = rowOf("E2E wildfire 12 km"); await expect(row).toBeVisible();
  await row.getByTestId("q-dup").click(); await expect(rowOf("E2E wildfire 12 km (copy)")).toBeVisible();
  // featured queries are protected: no delete/edit buttons
  const feat = page.getByTestId("q-row").filter({ hasText: "featured · protected" }).first(); await expect(feat.getByTestId("q-del")).toHaveCount(0); await expect(feat.getByTestId("q-edit")).toHaveCount(0);
  await row.getByTestId("q-run").click(); await expect(page.getByTestId("metric-buffer_area").locator(".l")).toContainText("12 km", { timeout: 60_000 });
  await page.goto("/queries"); page.on("dialog", d => d.accept());
  for (const t of ["E2E wildfire 12 km (copy)", "E2E wildfire 12 km"]) { await rowOf(t).getByTestId("q-del").click(); await expect(rowOf(t)).toHaveCount(0); }
  expect(errors).toEqual([]);
});

test("investigate → case workspace → graph ↔ map sync → notes → report → saved case reopens", async ({ page, context, errors }) => {
  await runCard(page, "quake_infrastructure"); await mapReady(page);
  await page.locator("table.tbl tr.click").first().click(); await expect(page.getByTestId("selected")).toBeVisible();
  await page.getByTestId("investigate").click(); await expect(page.getByTestId("case-page")).toBeVisible({ timeout: 60_000 });
  const url = page.url(); await expect(page.getByTestId("graph")).toBeVisible();
  const nodes = page.getByTestId("node"); expect(await nodes.count()).toBeGreaterThanOrEqual(2); expect(await page.getByTestId("edge").count()).toBeGreaterThanOrEqual(1);
  // graph -> map & detail
  await nodes.nth(1).click(); await expect(page.getByTestId("entity-detail")).toBeVisible(); await mapReady(page);
  await expect.poll(() => page.evaluate(() => !!(window as any).__gfmap?.getSource("sel")), { timeout: 15_000 }).toBeTruthy();
  // edge derivation is inspectable
  await page.getByTestId("edge").first().dispatchEvent("click"); await expect(page.getByTestId("edge-detail")).toContainText(/Method:/); await expect(page.getByTestId("edge-detail")).toContainText(/params/);
  // map -> graph: click a rendered entity point on the map
  const hit = await page.evaluate(() => { const m = (window as any).__gfmap; const f = m.queryRenderedFeatures({ layers: ["gf-entities-pt"] })[0]; if (!f) return null; const p = m.project(f.geometry.coordinates), r = m.getCanvas().getBoundingClientRect(); return { x: r.left + p.x, y: r.top + p.y, id: f.properties._id }; });
  if (hit) { await page.mouse.click(hit.x, hit.y); await expect(page.getByTestId("entity-detail")).toBeVisible(); }
  // timeline tab, notes, bookmarks
  await page.getByTestId("ctab-timeline").click(); await expect(page.getByTestId("timeline-panel")).toBeVisible();
  await page.getByTestId("ctab-notes").click(); await page.getByTestId("notes").fill("E2E note: verify epicentre distance"); await page.getByTestId("save-notes").click();
  // report in new tab
  const [rep] = await Promise.all([context.waitForEvent("page"), page.getByTestId("case-report").click()]); await rep.waitForLoadState();
  for (const t of ["Relationships (with derivation)", "E2E note: verify epicentre distance", "Source inventory", "Caveats and limitations"]) await expect(rep.getByText(t).first()).toBeVisible(); await rep.close();
  // saved case persists and is listed
  await page.goto("/investigations"); await expect(page.getByTestId("case-card").first()).toBeVisible(); await page.goto(url); await expect(page.getByTestId("graph")).toBeVisible();
  await page.getByTestId("ctab-notes").click(); await expect(page.getByTestId("notes")).toHaveValue(/E2E note/);
  expect(errors).toEqual([]);
});

test("AI hypotheses stay separate from graph edges", async ({ page }) => {
  await runCard(page, "aviation_weather"); await mapReady(page); await page.getByTestId("tab-results").click();
  await page.locator("table.tbl tr.click").first().click(); await page.getByTestId("investigate").click(); await expect(page.getByTestId("case-page")).toBeVisible({ timeout: 60_000 });
  const edgesBefore = await page.getByTestId("edge").count(); await page.getByTestId("ctab-ai").click(); await page.getByTestId("gen-hyp").click();
  await expect(page.getByText(/unverified suggestions/)).toBeVisible(); await page.waitForTimeout(500);
  expect(await page.getByTestId("edge").count()).toBe(edgesBefore);
});

test("export report from a scenario and reset demo keeps saved data", async ({ page, context }) => {
  await runCard(page, "population_insights");
  const [rep] = await Promise.all([context.waitForEvent("page"), page.getByTestId("export").click()]); await rep.waitForLoadState();
  for (const t of ["Result summary", "Reproducibility", "Source inventory", "Print / Save as PDF"]) await expect(rep.getByText(t).first()).toBeVisible(); await rep.close();
  await page.goto("/reports"); await expect(page.getByTestId("report-row").first()).toBeVisible();
  await page.goto("/"); await page.getByTestId("reset-demo").click(); await expect(page.getByText(/Demo reset/)).toBeVisible();
  await page.goto("/reports"); await expect(page.getByTestId("report-row").first()).toBeVisible();   // reports survive Reset Demo
});

test("surprise me opens a scenario that works", async ({ page }) => {
  await page.goto("/"); await page.getByTestId("surprise").click(); await expect(page.getByTestId("result-title")).toBeVisible({ timeout: 60_000 }); await expect(page.locator(".metric").first()).toBeVisible();
});

test("maritime replay plays genuine historical observations", async ({ page }) => {
  await runCard(page, "maritime_weather"); await mapReady(page); await expect(page.getByTestId("replay")).toBeVisible();
  await page.getByRole("button", { name: /Play replay/ }).click(); await page.waitForTimeout(2500); await page.getByRole("button", { name: /Pause replay/ }).click();
  await expect(page.getByTestId("replay")).toContainText(/Historical AIS/);
  const n = await page.evaluate(() => { const s = (window as any).__gfmap?.getSource("rp-pts"); return s ? 1 : 0; }); expect(n).toBe(1);
});

test("missing local model never breaks computed results", async ({ page }) => {
  await page.route("**/api/executions/*/narrative", r => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ available: false, reason: "Local model unavailable — deterministic results shown without an AI narrative.", text: null }) }));
  await runCard(page, "population_insights"); await expect(page.getByTestId("narrative")).toContainText(/unavailable/i); await expect(page.locator(".metric").first()).toBeVisible();
});

test("electoral results are explicitly unavailable, never invented", async ({ page }) => {
  await runCard(page, "electoral_geography"); await expect(page.getByText(/Aggregate election results are not loaded/).first()).toBeVisible(); await expect(page.getByTestId("metric-results").locator(".v")).toHaveText(/unavailable/);
});

test("map tools: region search flies to a place; box selection reports per-layer counts; layer presets work", async ({ page }) => {
  await runCard(page, "quake_infrastructure"); await mapReady(page);
  await page.getByTestId("region-search").fill("Napa"); await page.getByRole("option", { name: /Napa, CA/ }).first().click();
  await page.waitForTimeout(1200); const c = await page.evaluate(() => (window as any).__gfmap.getCenter()); expect(c.lng).toBeLessThan(-121.5); expect(c.lng).toBeGreaterThan(-123); expect(c.lat).toBeGreaterThan(38); expect(c.lat).toBeLessThan(39);
  await openLayers(page); await page.getByTestId("preset-all").click(); await page.getByTestId("area-box").click();
  const box = await page.locator(".mapbox").boundingBox(); await page.mouse.move(box!.x + box!.width * 0.45, box!.y + box!.height * 0.45); await page.mouse.down(); await page.mouse.move(box!.x + box!.width * 0.8, box!.y + box!.height * 0.8, { steps: 6 }); await page.mouse.up();
  await expect(page.getByTestId("area-result")).toBeVisible(); await expect(page.getByTestId("area-result")).toContainText(/Hospitals|Census tracts|USGS/);
  await page.getByTestId("preset-none").click(); await expect.poll(() => page.evaluate(() => (window as any).__gfmap.getLayoutProperty("gf-hospitals-sym", "visibility"))).toBe("none");
});
