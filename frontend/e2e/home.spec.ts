import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

import { syntheticJd, syntheticPdf } from "./synthetic";

const RESUME_LINES = [
  "SUMMARY",
  "Synthetic engineer who builds widgets.",
  "Experience",
  "Example Corp, Widget Engineer",
  "Skills:",
  "Python, SQL",
  "Education",
  "Example University",
];

function region(page: Page, name: RegExp | string) {
  return page.getByRole("region", { name });
}

test("Home reflects the manual workflow and stays fresh without a reload", async ({ page }) => {
  const tag = String(Date.now());
  const email = `e2e-${tag}@example.test`;
  const followUp = `Follow up on synthetic application ${tag}`;
  const task = `Prepare synthetic notes ${tag}`;

  const login = await page.request.post("/api/v1/auth/test-login", {
    data: { email, name: "E2E Person" },
  });
  expect(login.status()).toBe(204);

  await page.goto("/");
  await expect(page.getByRole("link", { name: "Home" })).toBeVisible();
  await expect(page.getByText(/spent today/)).toBeVisible();
  await expect(region(page, /^Now/).getByText("Nothing is due. You are caught up.")).toBeVisible();
  await expect(region(page, "Decide").getByText("No high-priority opportunities are waiting.")).toBeVisible();
  await expect(region(page, "Review").getByText("Nothing is waiting for review.")).toBeVisible();

  await page.goto("/opportunities");
  await page.getByRole("textbox", { name: "Job description" }).fill(syntheticJd(tag));
  await page.getByRole("button", { name: "Add and extract" }).click();
  await expect(page.getByText("Added. Extraction is running.")).toBeVisible();
  const posting = page.locator("main a[href^='/opportunities/']").first();
  await expect(posting).toBeVisible();
  await posting.click();
  await expect(page.getByText("Extraction finished.")).toBeVisible();
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page.getByRole("button", { name: "Confirm apply" }).click();
  await expect(page.getByText("You applied to this posting.")).toBeVisible();

  await page.goto("/actions");
  await page.getByRole("combobox", { name: "Kind" }).selectOption("follow_up");
  await page.getByRole("textbox", { name: "Title" }).fill(followUp);
  await page.getByRole("button", { name: "Add action" }).click();
  await expect(page.getByText("Action added.")).toBeVisible();
  await page.getByRole("combobox", { name: "Kind" }).selectOption("custom");
  await page.getByRole("textbox", { name: "Title" }).fill(task);
  await page.getByRole("button", { name: "Add action" }).click();
  await expect(page.getByRole("listitem").filter({ hasText: task })).toBeVisible();

  await page.goto("/");
  const now = region(page, /^Now/);
  await expect(now.getByText(task)).toBeVisible();
  await expect(now.getByText(followUp)).toHaveCount(0);
  await expect(region(page, /^Relationships/).getByText(followUp)).toBeVisible();
  const pipeline = region(page, /^Pipeline/);
  await expect(pipeline.getByText("Applied 1")).toBeVisible();
  await expect(pipeline.getByText("Application submitted")).toBeVisible();

  await page.evaluate(() => {
    (window as unknown as { loadMarker: number }).loadMarker = 1;
  });
  await now.getByRole("button", { name: "Complete" }).click();
  await expect(now.getByText(task)).toHaveCount(0);
  await expect(now.getByText("Nothing is due. You are caught up.")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { loadMarker?: number }).loadMarker)).toBe(1);

  await page.goto("/resumes");
  await page.getByLabel("Resume file (PDF or DOCX)").setInputFiles({
    name: "synthetic-resume.pdf",
    mimeType: "application/pdf",
    buffer: syntheticPdf(RESUME_LINES),
  });
  await page.getByLabel(/Also extract evidence/).check();
  await page.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText(/Evidence was extracted\./)).toBeVisible({ timeout: 90_000 });

  await page.goto("/");
  const review = region(page, /^Review/);
  await expect(review.getByText(/\d+ proposals? to review/)).toBeVisible();
  await expect(review.getByText("From resume extraction")).toBeVisible();
  await review.getByRole("link", { name: "Open" }).click();
  await expect(page).toHaveURL(/\/review\?source=extraction$/);
  await expect(page.getByText("Showing proposals from resume extraction.")).toBeVisible();

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  const me = await page.request.get("/api/v1/auth/me");
  expect(me.status()).toBe(401);
});
