import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("fixture navigation creates an investigation and case, with scoped membership", async ({ page }) => {
  await page.goto("/dev-workspace?role=investigator");
  await expect(page.getByText("Matching check", { exact: true })).toBeVisible();
  await page.getByRole("navigation", { name: "Workspace navigation" }).getByRole("link", { name: "Investigations" }).click();
  await page.getByRole("link", { name: "New investigation" }).click();
  await page.getByLabel("Title").fill("Fixture navigation investigation");
  await page.getByRole("button", { name: "Create investigation", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Fixture navigation investigation" })).toBeVisible();
  await page.getByRole("link", { name: "New case" }).click();
  await page.getByLabel("Title").fill("Fixture navigation case");
  await page.getByRole("button", { name: "Create case", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Fixture navigation case" })).toBeVisible();
  await page.getByRole("link", { name: "Membership", exact: true }).click();
  const table = page.getByRole("table", { name: "Case memberships" });
  await expect(table).toContainText("investigator");
  const userId = "9ab00000-0000-4000-8000-000000000003";
  await page.getByLabel("Account ID").fill(userId);
  await page.getByRole("combobox", { name: "Role", exact: true }).selectOption("FORENSIC_ANALYST");
  await page.getByLabel("Reason").fill("Exercise assignment");
  await page.getByRole("button", { name: "Grant or update role" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Save membership" }).click();
  await expect(table.getByRole("row").filter({ hasText: userId })).toContainText("forensic analyst");
});

test("vault supports scoped filtering, sorting, cursor paging and page search", async ({ page }) => {
  await page.goto("/dev-workspace");
  await page.getByRole("link", { name: "Open vault" }).click();
  const table = page.getByRole("table", { name: "Evidence records" });
  await expect(table.getByRole("row")).toHaveCount(32);
  await page.getByLabel("Rows per page").selectOption("25");
  await expect(table.getByRole("row")).toHaveCount(26);
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(table.getByRole("row")).toHaveCount(7);
  await page.getByRole("button", { name: "Previous", exact: true }).click();
  await page.getByLabel("Order").selectOption("oldest");
  await expect(table.getByRole("columnheader", { name: "Recorded" })).toHaveAttribute("aria-sort", "ascending");
  await page.getByLabel("State").selectOption("QUARANTINED");
  await expect(table.getByRole("row")).toHaveCount(2);
  await page.getByLabel("Find on this page").fill("unmatched");
  await expect(page.getByText("No results on this page.")).toBeVisible();
  await page.getByLabel("Find on this page").clear();
  const report = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(report.violations).toEqual([]);
  await page.getByRole("link", { name: "Access policy snapshot.json" }).click();
  const latest = page.getByRole("region", { name: "Latest recorded integrity check" });
  await expect(latest.getByText("Hash mismatch", { exact: true })).toHaveClass(/record-badge-error/);
  await page.getByRole("link", { name: "Evidence vault", exact: true }).click();
  await page.getByRole("link", { name: "Shift review notes.txt" }).click();
  await expect(latest.getByText("Integrity unknown", { exact: true })).toHaveClass(/record-badge-neutral/);
  await expect(latest).toContainText("No verification observations recorded.");
});

test("custodian fixture validates file selection and displays pending verification", async ({ page }) => {
  await page.goto("/dev-workspace?role=custodian");
  await page.getByRole("link", { name: "Open vault" }).click();
  await page.getByRole("link", { name: "Acquire evidence" }).click();
  await page.getByRole("button", { name: "Reserve and upload" }).click();
  await expect(page.getByLabel("Evidence label")).toBeFocused();
  await expect(page.getByLabel("Evidence label")).toHaveAccessibleDescription("Enter an evidence label.");
  await page.getByLabel("Evidence label").fill("Test import");
  await page.getByLabel("Declared source").fill("Local fixture");
  await page.getByLabel("Acquisition method").fill("Manual export");
  await page.getByRole("button", { name: "Reserve and upload" }).click();
  await expect(page.getByText("Choose one file.", { exact: true })).toBeVisible();
  await expect(page.getByLabel("File", { exact: true })).toBeFocused();
  await page.getByLabel("File", { exact: true }).setInputFiles({
    name: "example.txt", mimeType: "text/plain", buffer: Buffer.from("synthetic attachment"),
  });
  await page.getByRole("button", { name: "Reserve and upload" }).click();
  await expect(page.getByText("This synthetic attempt models pending verification.")).toBeVisible();
  await expect(page.getByText("The server confirmed acquisition completion.")).toHaveCount(0);
});

test("integrity request distinguishes pending and verified observation and copies the digest", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/dev-workspace?role=investigator");
  await page.getByRole("link", { name: "Workstation access log.txt" }).click();
  const copy = page.getByRole("button", { name: "Copy SHA-256", exact: true });
  await copy.hover();
  await expect(page.locator(".technical-tooltip")).toHaveCSS("animation-name", "tooltip-in");
  await page.keyboard.press("Escape");
  await page.mouse.move(0, 0);
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await copy.focus();
  await expect(page.getByRole("tooltip")).toHaveText("Copy to clipboard");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await expect(copy).toBeFocused();
  await copy.press("Enter");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("af73".repeat(16));
  await page.getByRole("button", { name: "Request verification" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Verification pending" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Verified observation" })).toBeVisible({ timeout: 10000 });
  await expect(page.getByText("Compared at", { exact: true })).toBeVisible();
});

test("custodian proposes and cancels a confirmed handoff without changing the holder", async ({ page }) => {
  await page.goto("/dev-workspace?role=custodian");
  await page.getByRole("link", { name: "Workstation access log.txt" }).click();
  await page.getByRole("tab", { name: "Chain of custody" }).click();
  const holder = page.getByText("Current holder:", { exact: false });
  await expect(holder).toContainText("000000000004");
  await page.getByLabel("Transfer reason").fill("Synthetic exercise");
  await page.getByLabel("Recipient account ID").fill("9ab00000-0000-4000-8000-000000000003");
  const propose = page.getByRole("button", { name: "Propose transfer" });
  const dialog = page.getByRole("alertdialog");
  await propose.press("Enter");
  await expect(dialog).toHaveCSS("animation-name", "none");
  await expect(dialog.getByRole("button", { name: "Cancel" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(propose).toBeFocused();
  await propose.click();
  await expect(dialog).toHaveCSS("animation-name", "dialog-in");
  await page.getByRole("alertdialog").getByRole("button", { name: "Send proposal" }).click();
  await expect(page.getByText("Transfer proposed.", { exact: true })).toBeVisible();
  await page.getByLabel("Transfer reason").fill("Exercise complete");
  await page.getByRole("button", { name: "Cancel transfer", exact: true }).click();
  await expect(dialog).toHaveAccessibleName("Cancel transfer");
  await dialog.getByRole("button", { name: "Cancel transfer", exact: true }).click();
  await expect(page.getByText("Transfer cancelled.", { exact: true })).toBeVisible();
  await expect(holder).toContainText("000000000004");
});

test("mobile drawer restores focus on dismissal with and without motion", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/dev-workspace");
  const trigger = page.getByRole("button", { name: "Open navigation" });
  const drawer = page.getByRole("dialog", { name: "Workspace" });
  await trigger.click();
  await expect(drawer).toHaveCSS("animation-name", "drawer-in");
  await expect(drawer.getByRole("button", { name: "Close navigation" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(drawer).toHaveCount(0);
  await expect(trigger).toBeFocused();
  await trigger.press("Enter");
  await expect(drawer).toHaveCSS("animation-name", "none");
  await page.keyboard.press("Shift+Tab");
  await expect(drawer.getByRole("link", { name: "Processing queue" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await trigger.click();
  await expect(drawer).toHaveCSS("animation-name", "none");
  await expect(page.locator(".drawer-overlay")).toHaveCSS("animation-name", "none");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
});

test("narrow vault exposes its scroll region and custody hides a reason without a transfer action", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/dev-workspace?role=investigator");
  await page.getByRole("link", { name: "Open vault" }).click();
  await expect(page.getByText("Scroll the table to see all columns.", { exact: false })).toBeVisible();
  const table = page.getByRole("region", { name: "Evidence records" });
  await expect(table).toHaveAccessibleDescription(/use the arrow keys/);
  await table.focus();
  await table.press("ArrowRight");
  await expect.poll(() => table.evaluate((element) => element.scrollLeft)).toBeGreaterThan(0);
  await page.getByRole("link", { name: "Workstation access log.txt" }).click();
  await page.getByRole("tab", { name: "Chain of custody" }).click();
  await expect(page.getByText("No transfer requests returned.")).toBeVisible();
  await expect(page.getByLabel("Transfer reason")).toHaveCount(0);
});

test("forensic finding markup is inert and artifact provenance is accessible", async ({ page }) => {
  await page.goto("/dev-workspace");
  await page.getByRole("link", { name: "Workstation access log.txt" }).click();
  await page.getByRole("tab", { name: "Forensic analysis" }).click();
  await page.getByRole("list", { name: "Job history" }).getByRole("listitem")
    .filter({ hasText: "Succeeded" }).getByRole("button").click();
  const warning = page.getByText("<svg onload=alert(1)> synthetic text", { exact: true });
  await expect(warning).toBeVisible();
  expect(await warning.locator("svg").count()).toBe(0);
  await expect(page.getByRole("button", { name: "Download derived artifact" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Copy artifact source SHA-256" })).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations).toEqual([]);
});

test("processing queue shows scoped jobs and settings advertise missing live operations", async ({ page }) => {
  await page.goto("/dev-workspace");
  await page.getByRole("link", { name: "Processing queue" }).click();
  await page.getByRole("combobox", { name: "Queue case" }).selectOption({ label: "Workstation access review" });
  await page.getByRole("combobox", { name: "Queue evidence" }).selectOption({ label: "Workstation access log.txt" });
  const jobs = page.getByRole("list", { name: "Job history" });
  await expect(jobs).toContainText("Queued");
  await jobs.getByRole("listitem").filter({ hasText: "Succeeded" }).getByRole("button").click();
  await expect(page.getByText("Elapsed to finish")).toBeVisible();
  await page.goto("/dev-workspace?role=administrator");
  await page.getByRole("link", { name: "Administration" }).click();
  await expect(page.getByText("This operation requires the live API", { exact: false })).toBeVisible();
});
