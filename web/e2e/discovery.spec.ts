import { test, expect, CARDS, runCard, mapReady, openLayers } from "./helpers";

test("dashboard renders eight cards with AI capability labels, status, ask box, health indicators", async ({ page, errors }) => {
  await page.goto("/");
  await expect(page.getByTestId("ask-input")).toBeVisible();
  for (const k of CARDS) {
    const c = page.getByTestId(`card-${k}`); await expect(c).toBeVisible();
    await expect(c.getByLabel("AI capabilities demonstrated")).toBeVisible();
    await expect(c.locator(".chip.cap").first()).toBeVisible();
    await expect(c.locator(".state")).toContainText(/Cached|Historical|Local model|Live/i);
    await expect(c.getByTestId(`run-${k}`)).toBeVisible();
  }
  await expect(page.getByTestId("mode-badge")).toContainText(/offline fixtures/i);
  await expect(page.getByTestId("feed-health")).toContainText(/packs/);
  await expect(page.getByRole("button", { name: /Surprise Me/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Reset Demo/ })).toBeVisible();
  expect(errors).toEqual([]);
});

test("first-run tour appears once and is dismissible by keyboard", async ({ browser }) => {
  const ctx = await browser.newContext(); const page = await ctx.newPage();
  await page.goto("/"); await expect(page.getByTestId("tour")).toBeVisible();
  await page.keyboard.press("Escape"); await expect(page.getByTestId("tour")).toBeHidden();
  await page.reload(); await expect(page.getByTestId("tour")).toBeHidden(); await ctx.close();
});

for (const k of CARDS) {
  test(`card workflow runs end-to-end: ${k}`, async ({ page, errors }) => {
    await runCard(page, k);
    await expect(page.locator(".metric").first()).toBeVisible();
    await expect(page.locator(".state").first()).toBeVisible();
    if (k !== "computer_vision") { await mapReady(page); await openLayers(page); await expect(page.locator(".layerrow").first()).toBeVisible(); await page.getByTestId("tab-evidence").click(); await expect(page.getByText(/^E1$/).first()).toBeVisible(); await page.getByTestId("tab-sources").click(); await expect(page.getByText(/licence:/).first()).toBeVisible(); }
    else await expect(page.locator("img[alt^='Annotated']")).toBeVisible();
    await expect(page.getByTestId("investigate")).toBeVisible();
    await expect(page.getByTestId("back")).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("keyboard: slash focuses ask; every button has an accessible name", async ({ page }) => {
  await page.goto("/"); await expect(page.getByTestId("card-aviation_weather")).toBeVisible(); await page.keyboard.press("/"); await expect(page.getByTestId("ask-input")).toBeFocused();
  const unnamed = await page.$$eval("button, a[href]", els => els.filter(e => !(e.textContent || "").trim() && !e.getAttribute("aria-label") && !e.getAttribute("title")).length);
  expect(unnamed).toBe(0);
});

test("responsive: no horizontal scroll at tablet width", async ({ page }) => {
  await page.setViewportSize({ width: 820, height: 1100 });
  for (const url of ["/", "/run/population_insights", "/sources"]) { await page.goto(url); await page.waitForTimeout(1500); const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth); expect(over, url).toBeLessThanOrEqual(2); }
});
