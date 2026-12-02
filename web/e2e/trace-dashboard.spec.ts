import { test, expect, runCard } from "./helpers";

test("AI Execution Trace: collapsed by default, fixed workflow shown as fixed, mirrors recorded tool calls", async ({ page }) => {
  await runCard(page, "quake_infrastructure");
  const trace = page.getByTestId("ai-trace"); await expect(trace).toBeVisible(); expect(await trace.evaluate(e => (e as HTMLDetailsElement).open)).toBeFalsy();
  await trace.locator("summary").click();
  await expect(trace).toContainText("Fixed configuration"); await expect(trace).toContainText("None for workflow selection");
  await expect(trace).toContainText("No model chain-of-thought");
  await expect(trace.getByRole("region", { name: "Deterministic tools" })).toBeVisible();
  const n = await trace.locator("summary").innerText(); expect(n).toMatch(/\d+ tools? · \d+ ms · narrative/);
});

test("AI Execution Trace: a custom ask shows the model's chosen workflow and validated parameters", async ({ page }) => {
  await page.goto("/"); await page.getByRole("textbox").first().fill("Compare population density in Norfolk and Virginia Beach"); await page.keyboard.press("Enter");
  await expect(page.getByTestId("result-title")).toBeVisible({ timeout: 120_000 });
  const trace = page.getByTestId("ai-trace"); await trace.locator("summary").click();
  await expect(trace).toContainText("Local AI decisions"); await expect(trace.getByRole("region", { name: "Workflow and parameters" })).toContainText("Final validated");
});

for (const [w, h] of [[1440, 900], [1280, 800]] as const) {
  test(`dashboard shows at least 6 demo cards above the fold at ${w}x${h}`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h }); await page.goto("/");
    const cards = page.locator(".demo-card"); await expect(cards).toHaveCount(8);
    const visible = await cards.evaluateAll((els, vh) => els.filter(e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= (vh as number); }).length, h);
    expect(visible).toBeGreaterThanOrEqual(6);
    for (const c of await cards.all()) { await expect(c.getByRole("button", { name: /Run Demo/ }).or(c.getByRole("link", { name: /Run Demo/ }))).toBeVisible(); }
  });
}
