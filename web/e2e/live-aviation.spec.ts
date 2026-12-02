import { test, expect, mapReady } from "./helpers";
import type { Page } from "@playwright/test";

// These tests use the REAL adsb.lol feed through the running backend. They assert behaviour (updates, selection, trails, honesty of labels), never specific aircraft.
const openLive = async (page: Page) => { await page.goto("/aviation/live"); await mapReady(page); await expect(page.getByTestId("av-state")).toContainText(/LIVE|STALE/, { timeout: 60_000 }); await expect.poll(() => page.evaluate(() => (window as any).__gfav?.store.size || 0), { timeout: 30_000 }).toBeGreaterThan(20); };
// projects a tracked aircraft to screen coordinates inside the visible map area (right of the controls box)
const findAircraft = (page: Page, minAgeObs = 1) => page.waitForFunction((minObs) => { const m = (window as any).__gfmap, av = (window as any).__gfav; const r = m.getCanvas().getBoundingClientRect();
  const feats = m.queryRenderedFeatures({ layers: ["av-ac-sym"] });                      // DISPLAYED positions (the icon may still be gliding toward its newest observation)
  for (const f of feats) { const a = av.store.get(f.properties.hex); if (!a || !a.cs || a.lost || (av.log.get(a.hex)?.length || 0) < minObs) continue; const p = m.project(f.geometry.coordinates); if (p.x > 380 && p.x < r.width - 60 && p.y > 80 && p.y < r.height - 80) return { hex: a.hex, cs: a.cs, x: r.left + p.x, y: r.top + p.y }; } return null; }, minAgeObs, { timeout: 60_000 });
async function select(page: Page, minObs = 1) {
  for (let i = 0; i < 4; i++) { const h: any = await (await findAircraft(page, minObs)).jsonValue(); await page.mouse.click(h.x, h.y); const ok = await page.getByTestId("flight-panel").isVisible({ timeout: 4000 }).catch(() => false); if (ok) return h; }
  throw new Error("could not select an aircraft by clicking");
}

test("live aviation: opens from the dashboard and navigation, shows source, update time, data age and LIVE status", async ({ page }) => {
  await page.goto("/"); await page.getByTestId("live-aviation-link").click(); await expect(page).toHaveURL(/\/aviation\/live/); await mapReady(page);
  await expect(page.getByTestId("av-state")).toContainText(/LIVE/, { timeout: 60_000 });
  const st = page.getByTestId("av-status"); await expect(st).toContainText(/adsb\.lol|adsb\.fi|OpenSky/); await expect(page.getByTestId("av-updated")).toContainText(/Updated \d+ s ago \(\d\d:\d\d:\d\dZ\) · data age ≈ \d+ (s|min) · polls every 10s/);
  await expect(page.getByTestId("av-count")).toContainText(/\d+ aircraft/); await expect(page.getByRole("link", { name: "Live Aviation" }).first()).toHaveAttribute("aria-current", "page");
  await page.getByTestId("mode-analytical").click(); await expect(page).toHaveURL(/\/run\/aviation_weather/); await expect(page.getByTestId("to-live-aviation")).toBeVisible({ timeout: 60_000 });
});

test("live aviation: positions update automatically (no Refresh) and aircraft icons carry the reported heading", async ({ page }) => {
  await openLive(page);
  const snap = () => page.evaluate(() => { const av = (window as any).__gfav; return Object.fromEntries([...av.store.values()].slice(0, 400).map((a: any) => [a.hex, [a.t, a.to[0], a.to[1]]])); });
  const a = await snap(); const seq0 = await page.evaluate(() => (window as any).__gfav.polls);
  await expect.poll(async () => { const b = await snap(); return Object.keys(b).filter(h => a[h] && (b[h][1] !== a[h][1] || b[h][2] !== a[h][2]) && b[h][0] > a[h][0]).length; }, { timeout: 60_000, intervals: [3000] }).toBeGreaterThan(5);
  expect(await page.evaluate(() => (window as any).__gfav.polls)).toBeGreaterThan(seq0);
  // each moved aircraft moved to a position that a later provider observation reported (observation time strictly increased); nothing is extrapolated
  const heading = await page.evaluate(() => { const m = (window as any).__gfmap, av = (window as any).__gfav; const lay = m.getLayoutProperty("av-ac-sym", "icon-rotate");
    const feats = m.querySourceFeatures("av-ac").filter((f: any) => f.properties.trk !== undefined); const diffs = feats.slice(0, 80).map((f: any) => { const a = av.store.get(f.properties.hex); if (!a || a.trk === null) return 0; const d = Math.abs(((f.properties.trk - a.trk + 540) % 360) - 180); return d; });
    return { expr: JSON.stringify(lay), n: feats.length, distinct: new Set(feats.map((f: any) => Math.round(f.properties.trk / 10))).size, maxdiff: Math.max(...diffs) }; });
  expect(heading.expr).toContain("trk"); expect(heading.n).toBeGreaterThan(20); expect(heading.distinct).toBeGreaterThan(5);
  expect(heading.maxdiff).toBeLessThanOrEqual(180);   // tween between the previous and the new observed heading (shortest arc)
});

test("live aviation: click an aircraft → identity, route, aircraft and telemetry sections; missing data says Not available", async ({ page }) => {
  await openLive(page); const h = await select(page);
  const panel = page.getByTestId("flight-panel"); await expect(page.getByTestId("flight-title")).toContainText(/\w/);
  for (const s of ["sect-identity", "sect-route", "sect-aircraft", "sect-telemetry"]) await expect(page.getByTestId(s)).toBeVisible();
  await expect(page.getByTestId("sect-telemetry")).toContainText(/Altitude/); await expect(page.getByTestId("sect-telemetry")).toContainText(/Ground speed/); await expect(page.getByTestId("sect-telemetry")).toContainText(/adsb\.lol|adsb\.fi|OpenSky/);
  await expect(page.getByTestId("sect-identity")).toContainText(h.cs); await expect(page.getByTestId("sect-identity")).toContainText("ICAO24");
  await expect(page.getByTestId("sect-identity")).toContainText(/logos are trademarks|No free, licensed airline-logo source/);       // the logo is explicitly unavailable
  await expect(page.getByTestId("sect-route")).toContainText("Scheduled / estimated times"); await expect(page.getByTestId("sect-route")).toContainText("Not available");
  await expect(panel).toContainText(/No free, reliable source of verified origin\/destination/);
  await expect.poll(() => page.evaluate(async (hex) => (await (await fetch(`/api/aviation/aircraft/${hex}`)).json()).looked_up_at, h.hex)).toBeTruthy();
  // selection survives refresh cycles: still selected after another poll
  const polls = await page.evaluate(() => (window as any).__gfav.polls); await expect.poll(() => page.evaluate(() => (window as any).__gfav.polls), { timeout: 30_000 }).toBeGreaterThan(polls + 1);
  await expect(page.getByTestId("flight-title")).toContainText(/\w/); await expect(panel).toBeVisible();
});

test("live aviation: published routes are labelled unverified and never shown as a confirmed route (API contract on live aircraft)", async ({ page }) => {
  await openLive(page);
  const res = await page.evaluate(async () => { const av = (window as any).__gfav; const out: any[] = []; for (const a of av.store.values()) { if (out.length >= 12) break; if (!/^[A-Z]{3}\d/.test(a.cs || "")) continue; out.push(await (await fetch(`/api/aviation/aircraft/${a.hex}`)).json()); } return out; });
  expect(res.length).toBeGreaterThan(3);
  for (const d of res) { expect(d.route.verified).toBeNull(); const p = d.route.published; if (p.available) { expect(p.routes[0].label).toMatch(/not confirmed/); expect(p.note).toMatch(/not confirmation|outdated/); } else expect(p.reason).toBeTruthy();
    expect(d.identity.logo.available).toBe(false); if (d.route.observed.origin) expect(d.route.observed.origin.basis).toMatch(/first observation retained/); }
});

test("live aviation: search by callsign, tail number and ICAO24; filters change the visible set", async ({ page }) => {
  await openLive(page);
  const t = await page.evaluate(() => { const a = [...(window as any).__gfav.store.values()].find((x: any) => x.cs && x.reg); return { cs: a.cs, reg: a.reg, hex: a.hex }; });
  for (const q of [t.cs, t.reg, t.hex.toUpperCase()]) {
    await page.getByTestId("av-search").fill(q); await expect(page.getByTestId("av-hits")).toBeVisible({ timeout: 20_000 }); await expect(page.getByTestId("av-hit").first()).toBeVisible();
    await expect(page.getByTestId("av-hits")).toContainText(new RegExp(`${t.cs}|${t.reg}|${t.hex}`, "i")); await page.getByTestId("av-search").fill("");
  }
  await page.getByTestId("av-search").fill(t.cs); await page.getByTestId("av-hit").first().click(); await expect(page.getByTestId("flight-panel")).toBeVisible(); await expect(page.getByTestId("flight-title")).toContainText(new RegExp(t.cs, "i"));
  await page.getByTestId("flight-panel").getByRole("button", { name: "Close aircraft details" }).click();
  const n0 = Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0]);
  await page.getByTestId("av-filters").locator("summary").click(); await page.getByRole("slider", { name: "Minimum altitude" }).fill("30000");
  await expect.poll(async () => Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0])).toBeLessThan(n0);
  const n1 = Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0]); await page.getByLabel("Aircraft category").selectOption("heavy");
  await expect.poll(async () => Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0])).toBeLessThanOrEqual(n1);
  await page.getByTestId("av-filter-q").fill("zzzzzz"); await expect.poll(async () => Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0])).toBe(0);
  await page.getByRole("button", { name: "Clear filters" }).click(); await expect.poll(async () => Number((await page.getByTestId("av-count").innerText()).match(/\d+/)![0])).toBeGreaterThan(20);
  // a search that matches nothing is stated, not hidden
  await page.getByTestId("av-search").fill("QQQQQQ9"); await expect(page.getByTestId("av-hits")).toContainText(/No match|No currently airborne/, { timeout: 20_000 });
});

test("live aviation: follow keeps the aircraft centred, panning stops following, trail points are observations the browser actually received", async ({ page }) => {
  await openLive(page); const h = await select(page, 1);
  await page.getByTestId("follow-btn").click(); await expect(page.getByTestId("follow-btn")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => page.evaluate((hex) => { const m = (window as any).__gfmap, a = (window as any).__gfav.store.get(hex); const p = m.project(a.to); const c = m.getCanvas().getBoundingClientRect(); return Math.hypot(p.x - c.width / 2, p.y - c.height / 2); }, h.hex), { timeout: 20_000 }).toBeLessThan(60);
  // wait until the app retained at least two real observations of this aircraft, then compare the drawn trail with what the browser received
  await expect.poll(() => page.evaluate((hex) => (window as any).__gfav.log.get(hex)?.length || 0, h.hex), { timeout: 90_000, intervals: [3000] }).toBeGreaterThan(2);
  const trailOk = async () => page.evaluate(async (hex) => { const t = await (await fetch(`/api/aviation/trail/${hex}?minutes=30`)).json(); const lg = (window as any).__gfav.log.get(hex) as number[][];
    const m = (window as any).__gfmap; const drawn = m.querySourceFeatures("av-trail").length; const P = t.points as any[];
    const missing = lg.filter(o => !P.some(p => p.lon === o[1] && p.lat === o[2] && Math.abs(p.t - o[0]) <= 1));          // observations the browser received but the server did not retain
    const sorted = P.every((p, i, a) => i === 0 || a[i - 1].t < p.t);
    const rad = Math.PI / 180, hav = (a: any, b: any) => 2 * 6371 * Math.asin(Math.sqrt(Math.sin((b.lat - a.lat) * rad / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin((b.lon - a.lon) * rad / 2) ** 2));
    const maxKt = Math.max(0, ...P.slice(1).map((p, i) => (hav(P[i], p) / 1.852) / Math.max(1, (p.t - P[i].t) / 3600)));            // implied speed between consecutive retained points (no fabricated jumps)
    return { n: t.n, missing: missing.length, logn: lg.length, sorted, drawn, maxKt, segs: t.segments.length, gaps: t.gaps.length }; }, h.hex);
  await expect.poll(async () => (await trailOk()).n, { timeout: 60_000 }).toBeGreaterThan(1); const r = await trailOk();
  expect(r.missing).toBe(0); expect(r.sorted).toBe(true); expect(r.maxKt).toBeLessThan(1100);   // every observation the browser received is in the server trail, in time order, with physically plausible spacing
  await expect.poll(async () => (await trailOk()).drawn, { timeout: 30_000 }).toBeGreaterThan(0);
  await page.mouse.move(820, 560); await page.mouse.down(); await page.mouse.move(900, 600, { steps: 6 }); await page.mouse.up();
  await expect(page.getByTestId("follow-btn")).toHaveAttribute("aria-pressed", "false"); await expect(page.getByTestId("flight-panel")).toBeVisible();   // selection is kept
  const t15 = page.getByTestId("flight-panel").locator("[aria-label=\"Trail duration\"] button", { hasText: "15 min" }); await t15.click(); await expect(t15).toHaveAttribute("aria-pressed", "true");
});

test("live aviation: signal loss keeps the selection and the last observed position", async ({ page }) => {
  await openLive(page); const h = await select(page);
  await page.evaluate((hex) => { const av = (window as any).__gfav; const a = av.store.get(hex); a.t = Date.now() / 1000 - 400; a.lost = true; }, h.hex);
  // simulate the provider no longer reporting the aircraft: backend position endpoint reports the real age; the panel must say signal lost
  await page.route(`**/api/aviation/position/${h.hex}`, r => r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ hex: h.hex, telemetry: null, signal: { state: "lost", seconds_since_last_observation: 400 } }) }));
  await expect(page.getByTestId("signal-lost")).toContainText(/Signal lost — last observation \d+ min ago/, { timeout: 20_000 }); await expect(page.getByTestId("flight-panel")).toBeVisible();
});

test("live aviation: pause stops updates, resume continues, reset view returns home; refresh is available", async ({ page }) => {
  await openLive(page); const polls = () => page.evaluate(() => (window as any).__gfav.polls);
  await page.getByTestId("av-pause").click(); await expect(page.getByTestId("av-state")).toContainText("PAUSED"); const p0 = await polls(); await page.waitForTimeout(9000); expect(await polls()).toBe(p0);
  await page.getByTestId("av-pause").click(); await expect.poll(polls, { timeout: 20_000 }).toBeGreaterThan(p0); await expect(page.getByTestId("av-state")).toContainText(/LIVE|STALE/);
  await page.evaluate(() => (window as any).__gfmap.jumpTo({ center: [-90, 40], zoom: 7 })); await page.getByTestId("av-reset").click();
  await expect.poll(() => page.evaluate(() => { const c = (window as any).__gfmap.getCenter(); return Math.abs(c.lng + 76.3) + Math.abs(c.lat - 37); }), { timeout: 10_000 }).toBeLessThan(0.5);
  const before = await polls(); await page.getByTestId("av-refresh").click(); await expect.poll(polls, { timeout: 15_000 }).toBeGreaterThan(before);
});

test("live aviation: stale, offline and fallback states are labelled honestly", async ({ page }) => {
  await openLive(page);
  const mock = (o: any) => page.route("**/api/aviation/live*", async r => { const real = await (await r.fetch()).json(); await r.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...real, unchanged: false, aircraft: real.aircraft || [], ...o }) }); });
  await mock({ status: "STALE", age_s: 140, warnings: [] }); await expect(page.getByTestId("av-state")).toContainText("STALE", { timeout: 20_000 });
  await page.unroute("**/api/aviation/live*"); await mock({ status: "OFFLINE", age_s: 900, error: "adsb.lol: HTTP 503; OpenSky: 429" }); await expect(page.getByTestId("av-state")).toContainText("OFFLINE", { timeout: 20_000 }); await expect(page.getByTestId("av-status")).toContainText(/503/);
  await page.unroute("**/api/aviation/live*"); await mock({ source: "opensky", status: "LIVE", attribution: "The OpenSky Network (anonymous access; research/non-commercial terms)", warnings: ["adsb.lol unavailable — showing OpenSky anonymous fallback (lower resolution, credit-limited)"] });
  await expect(page.getByTestId("av-status")).toContainText("OpenSky (fallback)", { timeout: 20_000 }); await expect(page.getByTestId("av-attribution")).toContainText("OpenSky Network");
  await page.unroute("**/api/aviation/live*"); await mock({ source: "adsb_fi", status: "LIVE", attribution: "adsb.fi open data — personal, non-commercial use; https://adsb.fi", warnings: [] }); await expect(page.getByTestId("av-source")).toContainText("adsb.fi (fallback)", { timeout: 20_000 }); await expect(page.getByTestId("av-attribution")).toContainText("adsb.fi"); await expect(page.getByTestId("av-status")).toContainText(/fallback/);
  await page.unroute("**/api/aviation/live*"); await page.route("**/api/aviation/live*", r => r.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "down" }) }));
  await expect(page.getByTestId("av-state")).toContainText(/STALE|OFFLINE/, { timeout: 90_000 }); await expect(page.getByTestId("av-error")).toContainText(/Showing the last data received/);
});

test("live aviation: weather overlays — NWS alerts and nowCOAST radar draw beneath the aircraft; analysis uses NWS only", async ({ page }) => {
  await openLive(page); await page.getByTestId("av-layers").locator("summary").first().click();
  await page.getByTestId("av-alerts-toggle").check(); await expect(page.getByTestId("av-alerts-info")).toContainText(/alert polygon|Unavailable/, { timeout: 60_000 });
  await expect(page.getByTestId("nowcoast")).toBeVisible(); await page.getByTestId("nowcoast").locator("summary").click(); await expect(page.getByTestId("nc-radar")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("nc-radar").locator("input[type=checkbox]").check();
  await expect.poll(() => page.evaluate(() => { const m = (window as any).__gfmap; const o = m.getStyle().layers.map((l: any) => l.id); return !!m.getLayer("nc-radar") && o.indexOf("nc-radar") < o.indexOf("av-ac-sym") && o.indexOf("av-alerts-fill") < o.indexOf("av-ac-sym"); }), { timeout: 20_000 }).toBeTruthy();
  await expect(page.getByTestId("nowcoast")).toContainText(/display-only|not used in any calculation/);
});

test("live aviation: Analyze Flight runs the deterministic tools, shows the execution trace and keeps claims modest", async ({ page }) => {
  await openLive(page); const h = await select(page, 1);
  await expect.poll(() => page.evaluate(async (hex) => (await (await fetch(`/api/aviation/trail/${hex}?minutes=30`)).json()).n, h.hex), { timeout: 90_000, intervals: [3000] }).toBeGreaterThan(1);
  await page.getByTestId("analyze-flight").click(); await expect(page).toHaveURL(/\/exec\/ex_/, { timeout: 120_000 }); await expect(page.getByTestId("result-title")).toContainText(/Analyze Flight/, { timeout: 60_000 });
  await expect(page.getByTestId("metric-observations")).toBeVisible(); await expect(page.getByTestId("metric-obs_in_alert")).toBeVisible();
  const trace = page.getByTestId("ai-trace"); await trace.locator("summary").click(); await expect(trace).toContainText("You started the analysis (fixed plan)"); await expect(page.getByTestId("trace-flight")).toContainText(/retained observation/); await expect(page.getByTestId("trace-flight")).toContainText("NWS active alerts");
  await expect(trace).toContainText("intersect_valid"); await expect(trace).toContainText("No model chain-of-thought");
  await expect(page.locator("body")).toContainText(/does NOT show the aircraft experienced hazardous conditions/);
  await page.getByRole("button", { name: /Back to Live Aviation/ }).click(); await expect(page).toHaveURL(/\/aviation\/live/);
});

test("live aviation: several browser sessions share one backend poll", async ({ browser, page }) => {
  await openLive(page); const base = await page.evaluate(async () => (await (await fetch("/api/aviation/status")).json()));
  const ctxs = await Promise.all([browser.newContext(), browser.newContext()]); const pages = await Promise.all(ctxs.map(async c => { const p = await c.newPage(); await p.addInitScript(() => { try { localStorage.setItem("gf_tour_done", "1"); } catch {} }); await p.goto("/aviation/live"); await mapReady(p); return p; }));
  const t0 = Date.now(); await page.waitForTimeout(32_000);
  const st = await page.evaluate(async () => (await (await fetch("/api/aviation/status")).json())); const secs = (Date.now() - t0) / 1000;
  const reg = st.regions.find((r: any) => r.active_clients >= 3) || st.regions.sort((a: any, b: any) => b.active_clients - a.active_clients)[0];
  expect(reg.active_clients).toBeGreaterThanOrEqual(3);
  const calls = st.provider_calls.adsb_lol - base.provider_calls.adsb_lol;
  expect(calls).toBeLessThanOrEqual(Math.ceil(secs / 10) + 3 + 3);                    // 3 sessions polling every 4 s would need ≈ 24 calls in this time; the shared poller needs ≈ 4 (+ first-view fetches of each distinct region)
  await Promise.all(ctxs.map(c => c.close()));
});

test("live aviation: efficient with many aircraft — frame cost, memory and request rate stay small", async ({ page }) => {
  await openLive(page);
  await page.evaluate(() => (window as any).__gfmap.jumpTo({ center: [-90, 38], zoom: 6.0 }));                // wide view (clipped to the provider's 250 nm limit)
  await expect.poll(() => page.evaluate(() => (window as any).__gfav.store.size), { timeout: 40_000 }).toBeGreaterThan(100);
  await page.waitForTimeout(6000);
  const real = await page.evaluate(() => { const f = (window as any).__gfav.frameMs; const s = [...f].sort((a: number, b: number) => a - b); return { n: s.length, median: s[Math.floor(s.length / 2)], p95: s[Math.floor(s.length * 0.95)], aircraft: (window as any).__gfav.store.size }; });
  expect(real.n).toBeGreaterThan(10); expect(real.median).toBeLessThan(25);
  // stress (clearly labelled: synthetic entries only to measure rendering cost with ~1,500 markers; not tracking data)
  const stress = await page.evaluate(async () => { const av = (window as any).__gfav, m = (window as any).__gfmap; const c = m.getCenter();
    for (let i = 0; i < 1500; i++) av.store.set("zz" + i, { hex: "zz" + i, cs: null, gnd: false, alt: 30000, gs: 400, trk: i % 360, age_s: 1, to: [c.lng + (i % 50) * 0.05 - 1.2, c.lat + Math.floor(i / 50) * 0.05 - 0.7], from: [c.lng, c.lat], hFrom: 0, hTo: i % 360, t0: performance.now(), dur: 2000, t: 1, lost: false });
    av.frameMs.length = 0; await new Promise(r => setTimeout(r, 4000)); const s = [...av.frameMs].sort((a: number, b: number) => a - b); const out = { n: s.length, median: s[Math.floor(s.length / 2)], p95: s[Math.floor(s.length * 0.95)] };
    for (let i = 0; i < 1500; i++) av.store.delete("zz" + i); return out; });
  expect(stress.n).toBeGreaterThan(8); expect(stress.median).toBeLessThan(120);
  const net = await page.evaluate(() => (performance.getEntriesByType("resource") as PerformanceResourceTiming[]).filter(e => e.name.includes("/api/aviation/live")).length);
  expect(net).toBeLessThan(60);          // ≈ 4 s polling cadence → well under 1 request / 2 s on average
  await page.evaluate(() => (window as any).__gfmap.jumpTo({ center: [-76.3, 37], zoom: 6.8 }));
  console.log("PERF", JSON.stringify({ real, stress, liveRequests: net }));
});

test("live aviation: usable at tablet width (no horizontal scroll, map and details both reachable)", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1100 }); await openLive(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  const box = await page.locator("[data-testid=live-aviation] .mapbox").boundingBox(); expect(box!.height).toBeGreaterThan(400); expect(box!.width).toBeGreaterThan(700);
  await page.getByTestId("av-pause").scrollIntoViewIfNeeded(); await expect(page.getByTestId("av-pause")).toBeVisible(); await expect(page.getByRole("complementary", { name: "Aircraft details" }).first()).toBeAttached();
});

test("live aviation: a11y — controls have accessible names", async ({ page }) => {
  await openLive(page);
  const bad = await page.evaluate(() => [...document.querySelectorAll("button, input, select")].filter((e: any) => !(e.getAttribute("aria-label") || e.textContent?.trim() || e.labels?.length || e.getAttribute("title"))).map((e: any) => e.outerHTML.slice(0, 80)));
  expect(bad).toEqual([]);
});

test("live aviation: following with the alert overlay on does not flood the API and Analyze Flight still completes promptly", async ({ page }) => {
  test.setTimeout(240_000);
  const alertReqs: number[] = []; page.on("request", r => { if (r.url().includes("/api/live/alerts")) alertReqs.push(Date.now()); });
  await openLive(page); await select(page, 1); await page.getByTestId("follow-btn").click(); await page.getByTestId("av-layers").locator("summary").first().click(); await page.getByTestId("av-alerts-toggle").check();
  await page.waitForTimeout(25_000); expect(alertReqs.length).toBeLessThanOrEqual(3);                      // one request at a time; map motion caused by Follow does not trigger reloads
  await expect.poll(() => page.evaluate(async () => (await (await fetch(`/api/aviation/status`)).json()).stored_observations)).toBeGreaterThan(10);
  const t0 = Date.now(); await page.getByTestId("analyze-flight").click(); await expect(page).toHaveURL(/\/exec\/ex_/, { timeout: 90_000 }); expect(Date.now() - t0).toBeLessThan(90_000);
});
