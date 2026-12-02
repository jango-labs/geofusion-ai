import { readFileSync, existsSync } from "fs";
import { join } from "path";
import { test, expect, runCard, mapReady } from "./helpers";

// Optional cross-app token check: point these at local checkouts of the sibling apps to enable it.
const HUB = process.env.GEOFUSION_REF_HUB_UI ?? "";
const PV = process.env.GEOFUSION_REF_PHOTOVAULT_TOKENS ?? "";
const GF = join(__dirname, "../src/app/globals.css");
const hex = (css: string, name: string) => { const m = css.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{3,8})`)); return m ? m[1].toLowerCase() : null; };
const lum = (h: string) => { const [r, g, b] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const ratio = (a: string, b: string) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const AIU = join(__dirname, "../src/app/aiu-tokens.css");

test("shared tokens (aiu-tokens.css) match the Personal AI Hub (oracle.css) and AI PhotoVault tokens; GeoFusion names are aliases", () => {
  test.skip(!HUB || !PV || !existsSync(HUB + "/oracle.css") || !existsSync(PV), "reference apps not found on this machine");
  const hub = readFileSync(HUB + "/oracle.css", "utf8"), pv = readFileSync(PV, "utf8"), tok = readFileSync(AIU, "utf8"), gf = readFileSync(GF, "utf8");
  // [shared token, reference file, reference token]  (kelp-hi deliberately follows PhotoVault, not the Hub)
  const exact: [string, string, string][] = [["aiu-canvas", hub, "deep"], ["aiu-panel", hub, "abyss"], ["aiu-raised", hub, "kelp"], ["aiu-mist", hub, "mist"], ["aiu-text-2", hub, "silver"], ["aiu-phosphor", hub, "phosphor"], ["aiu-aqua", hub, "focus"],
    ["aiu-canvas", pv, "abyss-0"], ["aiu-panel", pv, "abyss-1"], ["aiu-raised", pv, "kelp"], ["aiu-text-2", pv, "text-2"], ["aiu-mist", pv, "mist"], ["aiu-phosphor", pv, "phosphor"], ["aiu-aqua", pv, "aqua"], ["aiu-teal-deep", pv, "teal"], ["aiu-pink", pv, "pink"], ["aiu-ok", pv, "ok"], ["aiu-warn", pv, "warn"], ["aiu-danger", pv, "danger"]];
  for (const [g, ref, r] of exact) expect(hex(tok, g), `--${g} vs ${r}`).toBe(hex(ref, r));
  expect(tok).toContain("--abyss-0: var(--aiu-canvas)");   // alias layer present
  expect(gf).toContain('@import "./aiu-tokens.css"'); expect(gf).not.toContain("linear-gradient(90deg, #cbfffc");   // the CTA gradient is gone
  expect(gf).toMatch(/--r-control:\s*var\(--aiu-r-control\)/); expect(tok).toMatch(/--aiu-r-control:\s*6px/); expect(tok).toMatch(/--aiu-r-card:\s*16px/); expect(gf).toMatch(/Inter|aiu-font-ui/);
});

test("design rules hold in the rendered UI: no shadows/glass, 6/12/16 px radii, Inter / Inter Tight, weights 400/500, AA contrast", async ({ page }) => {
  await runCard(page, "quake_infrastructure"); await mapReady(page); await page.waitForTimeout(800);
  const r = await page.evaluate(() => {
    const bad: string[] = []; const sel = ".card,.panel,.btn,input,select,.metric,.chip,.state,.banner,.tbl-wrap,.askbar,.layerbox,.tabs,.seg";
    document.querySelectorAll(sel).forEach(el => { const cs = getComputedStyle(el); const tag = el.className?.toString().slice(0, 30) || el.tagName;
      if (cs.boxShadow !== "none" && !cs.boxShadow.startsWith("rgba(0, 0, 0, 0)")) bad.push("shadow " + tag + " " + cs.boxShadow);
      if (cs.backdropFilter && cs.backdropFilter !== "none") bad.push("glass " + tag);
      const rad = parseFloat(cs.borderTopLeftRadius); if (rad > 16.5 && rad < 999) bad.push("radius " + tag + " " + rad); });
    const weights = new Set<string>(); document.querySelectorAll("body *").forEach(el => { if ((el.textContent || "").trim() && el.children.length === 0) weights.add(getComputedStyle(el).fontWeight); });
    const primary = document.querySelector(".btn.primary"); const ff = getComputedStyle(document.body).fontFamily;
    return { bad, weights: [...weights], primaryBg: primary ? getComputedStyle(primary).backgroundImage : "", primaryColor: primary ? getComputedStyle(primary).backgroundColor : "", ff, ctrl: parseFloat(getComputedStyle(document.querySelector(".btn")!).borderTopLeftRadius), card: parseFloat(getComputedStyle(document.querySelector(".metric, .card, .panel")!).borderTopLeftRadius) };
  });
  expect(r.bad).toEqual([]); expect(r.weights.every(w => ["400", "500"].includes(w)), r.weights.join()).toBeTruthy();
  expect(r.ff).toContain("Inter"); expect(r.ctrl).toBe(6); expect([12, 16]).toContain(r.card);
  if (r.primaryColor) { expect(r.primaryBg).toBe("none"); expect(r.primaryColor).toBe("rgb(109, 74, 255)"); }   // solid violet accent (#6d4aff), no gradient
  const c = await page.evaluate(() => { const rgb = (v: string) => { const t = document.createElement("i"); t.style.color = `var(--${v})`; document.body.appendChild(t); const col = getComputedStyle(t).color; t.remove(); return col; }; const names = ["abyss-0", "abyss-1", "kelp", "text-2", "text-3", "mist", "ok", "warn", "danger", "aqua", "info"]; return Object.fromEntries(names.map(n => [n, rgb(n)])); });
  const toHex = (rgb: string) => "#" + (rgb.match(/\d+/g) || []).slice(0, 3).map(n => Number(n).toString(16).padStart(2, "0")).join("");
  for (const bg of ["abyss-0", "abyss-1", "kelp"]) for (const fg of ["text-2", "text-3", "mist", "ok", "warn", "danger", "aqua", "info"]) expect(ratio(toHex(c[fg]), toHex(c[bg])), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
});

test("visual comparison artefacts: GeoFusion shell + the Hub's own components rendered side by side", async ({ page }) => {
  test.skip(!existsSync(HUB + "/oracle.css"), "Hub not found");
  await page.goto("/"); await expect(page.getByTestId("card-aviation_weather")).toBeVisible(); await page.waitForTimeout(500);
  await page.screenshot({ path: "../docs/screenshots/geofusion-discovery.png" });
  await runCard(page, "aviation_weather"); await mapReady(page); await page.waitForTimeout(2500); await page.screenshot({ path: "../docs/screenshots/geofusion-workspace.png" });
  const hubCss = readFileSync(HUB + "/app.css", "utf8") + readFileSync(HUB + "/oracle.css", "utf8");
  await page.setContent(`<style>${hubCss}</style><body style="padding:24px;background:#012624"><h1>Personal AI Hub — reference components (read-only render of ui/app.css + ui/oracle.css)</h1>
    <div class="card" style="max-width:520px;margin:12px 0"><h3>Card</h3><p>Surface #003734, 16px radius, no shadow.</p><button class="btn primary">Primary</button> <button class="btn">Secondary</button> <span class="pill green">ok</span> <span class="pill amber">warn</span></div>
    <div class="askbar" style="max-width:520px"><input class="askbar-input" placeholder="Ask the hub…" style="background:transparent;border:0;flex:1"/></div></body>`);
  await page.screenshot({ path: "../docs/screenshots/hub-reference-components.png", clip: { x: 0, y: 0, width: 900, height: 420 } });
});
