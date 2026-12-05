import { test, expect } from "@playwright/test";

test("fixture previews roles without authenticating or calling the API", async ({ page }) => {
  const apiRequests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/api/v1/")) apiRequests.push(request.url());
  });
  await page.goto("/dev-workspace");
  await expect(page.getByText("Development fixture.")).toBeVisible();
  const roles = page.getByRole("navigation", { name: "Fixture roles" });
  for (const role of ["Administrator", "Forensic Analyst", "Evidence Custodian", "Auditor", "Investigator"]) {
    await roles.getByRole("link", { name: role, exact: true }).click();
    await expect(roles.getByRole("link", { name: role, exact: true })).toHaveAttribute("aria-current", "page");
  }
  expect(await page.context().cookies()).toEqual([]);
  expect(apiRequests).toEqual([]);
});
