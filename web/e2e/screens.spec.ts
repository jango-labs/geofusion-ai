// Demo rehearsal: walks the scripted path in DEMO_GUIDE.md and saves screenshots to docs/screenshots (also a visual regression aid).
import { test, expect, CARDS, runCard, mapReady } from "./helpers";
const out = (n: string) => `../docs/screenshots/demo-${n}.png`;
test.describe.configure({ mode: "serial" });
for (const k of CARDS) test(`rehearsal screenshot: ${k}`, async ({ page }) => {
  await runCard(page, k); if (k !== "computer_vision") await mapReady(page);
  await page.waitForTimeout(k === "computer_vision" ? 500 : 3500);
  if (k === "maritime_weather") { await page.getByRole("button", { name: /Play replay/ }).click(); await page.waitForTimeout(3000); await page.getByRole("button", { name: /Pause replay/ }).click(); }
  await page.screenshot({ path: out(k) });
});
test("rehearsal: investigation workspace", async ({ page }) => {
  await runCard(page, "quake_infrastructure"); await mapReady(page); await page.locator("table.tbl tr.click").first().click(); await page.getByTestId("investigate").click();
  await expect(page.getByTestId("graph")).toBeVisible({ timeout: 60_000 }); await page.waitForTimeout(2500); await page.screenshot({ path: out("investigation"), fullPage: false });
  await page.getByTestId("ctab-timeline").click(); await page.waitForTimeout(500); await page.screenshot({ path: out("investigation-timeline"), fullPage: true });
});
test("rehearsal: live map, sources, queries, vision", async ({ page }) => {
  await page.goto("/map"); await mapReady(page); await page.waitForTimeout(9000); await page.screenshot({ path: out("livemap") });
  await page.goto("/sources"); await page.waitForTimeout(1500); await page.screenshot({ path: out("sources") });
  await page.goto("/queries"); await page.waitForTimeout(1500); await page.screenshot({ path: out("queries") });
  await page.goto("/vision"); await page.getByTestId("cv-sample-4").click(); await expect(page.getByTestId("cv-result")).toBeVisible({ timeout: 60_000 }); await page.waitForTimeout(800); await page.screenshot({ path: out("vision"), fullPage: true });
});
