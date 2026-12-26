import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test("blocked workspace is accessible and never requests protected APIs", async ({
  page,
}, testInfo) => {
  const requests: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/")) requests.push(r.url());
  });
  await page.goto("/events");
  await expect(
    page.getByRole("heading", { name: "Events Explorer" }),
  ).toBeVisible();
  await expect(
    page.getByText("Connect your workspace", { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Next page" })).toBeDisabled();
  await page.getByLabel("Event type", { exact: true }).fill("order.created");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page).toHaveURL(/event_type=order.created/);
  await page.reload();
  await expect(page.getByLabel("Event type", { exact: true })).toHaveValue(
    "order.created",
  );
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(page.getByLabel("Event type", { exact: true })).toHaveValue("");
  expect(requests).toEqual([]);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
  await page.locator("h1").click();
  await page.screenshot({
    path: `test-results/${testInfo.project.name}-events.png`,
    fullPage: true,
  });
});
test("navigation, theme, account and sign-in status work", async ({
  page,
}, testInfo) => {
  await page.goto("/events");
  await page.getByRole("button", { name: "Toggle color theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  if (testInfo.project.name === "mobile")
    await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "Failures", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Failures", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("PLANNED FEATURE")).toBeVisible();
  await page.getByRole("button", { name: "Open account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign-in status" }).click();
  await expect(
    page.getByRole("heading", { name: "Secure sign-in is on its way" }),
  ).toBeVisible();
  expect(await page.locator('input[type="password"]').count()).toBe(0);
  const keys = await page.evaluate(() => [
    ...Object.keys(localStorage),
    ...Object.keys(sessionStorage),
  ]);
  expect(keys.every((key) => key === "theme")).toBe(true);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
});

test("every workspace destination is reachable and dark mode is accessible", async ({
  page,
}, testInfo) => {
  await page.goto("/events");
  await page.getByRole("button", { name: "Toggle color theme" }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  await page.locator("h1").click();
  await page.screenshot({
    path: `test-results/${testInfo.project.name}-events-dark.png`,
    fullPage: true,
  });
  for (const label of [
    "Overview",
    "Events",
    "Failures",
    "Replay",
    "AI Copilot",
    "Knowledge Base",
    "Integrations",
    "Settings",
  ]) {
    if (testInfo.project.name === "mobile")
      await page.getByRole("button", { name: "Open navigation" }).click();
    await page
      .getByRole("navigation", { name: "Main navigation" })
      .getByRole("link", {
        name: label === "AI Copilot" ? /AI Copilot/ : label,
        exact: label !== "AI Copilot",
      })
      .click();
    await expect(
      page.getByRole("heading", {
        name: label === "Events" ? "Events Explorer" : label,
        exact: true,
      }),
    ).toBeVisible();
  }
});
