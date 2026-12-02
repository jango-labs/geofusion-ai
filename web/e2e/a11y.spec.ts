import AxeBuilder from "@axe-core/playwright";
import { test, expect, mapReady } from "./helpers";

const PAGES: [string, string][] = [["/", "discovery"], ["/run/population_insights", "workspace"], ["/queries", "queries"], ["/sources", "sources"], ["/vision", "vision"], ["/investigations", "investigations"], ["/settings", "settings"]];
for (const [url, name] of PAGES) {
  test(`accessibility (axe WCAG 2 A/AA): ${name}`, async ({ page }) => {
    await page.goto(url); await page.waitForTimeout(url.startsWith("/run") ? 4000 : 1500);
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).disableRules(["color-contrast-enhanced"]).exclude(".maplibregl-canvas-container").analyze();
    const bad = r.violations.filter(v => v.impact === "serious" || v.impact === "critical");
    expect(bad.map(v => `${v.id}: ${v.nodes.slice(0, 3).map(n => n.target.join(" ")).join(" | ")}`)).toEqual([]);
  });
}
