import { test, expect, type Page } from "@playwright/test";

const BASE = "/demo/workspace";
const CASE_ID = "4f72ee43-f86c-4b6c-9496-01c957086da7";
const SESSION_KEY = "evinexus-public-demo-role";

const accounts = [
  {
    role: "administrator",
    title: "Administrator",
    cases: false,
    queue: false,
    admin: true,
  },
  {
    role: "investigator",
    title: "Investigator",
    cases: true,
    queue: true,
    admin: false,
  },
  {
    role: "analyst",
    title: "Forensic Analyst",
    cases: true,
    queue: true,
    admin: false,
  },
  {
    role: "custodian",
    title: "Evidence Custodian",
    cases: true,
    queue: false,
    admin: false,
  },
  {
    role: "auditor",
    title: "Auditor",
    cases: true,
    queue: false,
    admin: false,
  },
] as const;

let apiRequests: string[];

test.beforeEach(async ({ page }) => {
  apiRequests = [];

  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;

    if (path.startsWith("/api/")) {
      apiRequests.push(request.url());
    }
  });

  await page.route("**/api/**", (route) => route.abort());
});

test.afterEach(async ({ page }) => {
  expect(apiRequests, "Unexpected backend API requests").toEqual([]);

  expect(
    await page.context().cookies(),
    "Demo must not create authentication cookies"
  ).toEqual([]);
});

async function login(page: Page, title: string) {
  await page.goto("/demo");

  await page.locator(".demo-role-card")
    .filter({
      has: page.getByText(title, { exact: true }),
    })
    .click();

  await page.getByRole("button", {
    name: "Launch workspace",
  }).click();

  await expect(page).toHaveURL(/\/demo\/workspace$/);

  await expect(
    page.getByText("Public demo workspace", { exact: true })
  ).toBeVisible();

  await expect(
    page.getByRole("navigation", { name: "Demo roles" })
      .getByRole("button", { name: title, exact: true })
  ).toHaveAttribute("aria-pressed", "true");
}

test("landing exposes demo and real sign-in separately", async ({ page }) => {
  await page.goto("/");

  const main = page.getByRole("main");

  await expect(
    main.getByRole("link", { name: "Live demo" })
  ).toHaveAttribute("href", "/demo");

  await expect(
    main.getByRole("link", { name: "Sign in" })
  ).toHaveAttribute("href", "/sign-in");

  await main.getByRole("link", { name: "Live demo" }).click();

  await expect(page).toHaveURL(/\/demo$/);

  await expect(
    page.getByRole("heading", { name: "Explore EviNexus." })
  ).toBeVisible();
});

test("public demo displays five accounts and isolation disclosure", async ({ page }) => {
  await page.goto("/demo");

  await expect(page.locator(".demo-role-card")).toHaveCount(5);

  await expect(
    page.getByText("Isolated demonstration", { exact: true })
  ).toBeVisible();

  await expect(
    page.getByText("No production account is authenticated.", {
      exact: false,
    })
  ).toBeVisible();
});

test("invalid demo password is rejected", async ({ page }) => {
  await page.goto("/demo");

  await page.getByLabel("Demo password").fill("invalid-password");

  await page.getByRole("button", {
    name: "Launch workspace",
  }).click();

  await expect(page.locator("form").getByRole("alert")).toContainText(
    "Select a demo account and use the published demo password."
  );

  await expect(page).toHaveURL(/\/demo$/);

  expect(
    await page.evaluate((key) => sessionStorage.getItem(key), SESSION_KEY)
  ).toBeNull();
});

test("workspace requires a selected demo account", async ({ page }) => {
  await page.goto(BASE);

  await expect(
    page.getByRole("heading", { name: "Select a demo account" })
  ).toBeVisible();

  await expect(
    page.getByRole("link", { name: "Return to demo sign in" })
  ).toHaveAttribute("href", "/demo");
});

for (const account of accounts) {
  test(`${account.title} login and navigation permissions`, async ({ page }) => {
    await login(page, account.title);

    expect(
      await page.evaluate((key) => sessionStorage.getItem(key), SESSION_KEY)
    ).toBe(account.role);

    const nav = page.getByRole("navigation", {
      name: "Workspace navigation",
    });

    await expect(
      nav.getByRole("link", { name: "Command center" })
    ).toBeVisible();

    await expect(
      nav.getByRole("link", { name: "Investigations", exact: true })
    ).toHaveCount(account.cases ? 1 : 0);

    await expect(
      nav.getByRole("link", { name: "Cases", exact: true })
    ).toHaveCount(account.cases ? 1 : 0);

    await expect(
      nav.getByRole("link", { name: "Processing queue" })
    ).toHaveCount(account.queue ? 1 : 0);

    await expect(
      nav.getByRole("link", { name: "Administration" })
    ).toHaveCount(account.admin ? 1 : 0);

    await expect(
      nav.getByRole("link", { name: "Account", exact: true })
    ).toHaveCount(0);
  });
}

const restrictedRoutes = [
  ["Administrator", "/cases"],
  ["Administrator", "/investigations"],
  ["Investigator", "/administration"],
  ["Forensic Analyst", "/investigations/new"],
  ["Evidence Custodian", "/queue"],
  ["Auditor", "/administration"],
  ["Auditor", "/investigations/new"],
  ["Auditor", `/cases/${CASE_ID}/acquire`],
  ["Forensic Analyst", `/cases/${CASE_ID}/audit`],
  ["Evidence Custodian", `/cases/${CASE_ID}/reports`],
] as const;

for (const [role, path] of restrictedRoutes) {
  test(`${role} cannot access ${path}`, async ({ page }) => {
    await login(page, role);

    await page.goto(`${BASE}${path}`);

    await expect(
      page.getByRole("heading", { name: "Access restricted" })
    ).toBeVisible();

    await expect(
      page.getByRole("link", { name: "Return to command center" })
    ).toBeVisible();
  });
}

test("recorded synthetic cases are available without a backend", async ({ page }) => {
  await login(page, "Investigator");

  await page.goto(`${BASE}/cases`);

  for (const title of [
    "Synthetic Email Evidence Examination",
    "Synthetic Network Activity Examination",
    "Image Metadata and Duplicate Examination",
  ]) {
    await expect(
      page.getByText(title, { exact: true })
    ).toBeVisible();
  }
});

test("demo role selection survives reload", async ({ page }) => {
  await login(page, "Forensic Analyst");

  await page.reload();

  await expect(
    page.getByRole("navigation", { name: "Demo roles" })
      .getByRole("button", { name: "Forensic Analyst", exact: true })
  ).toHaveAttribute("aria-pressed", "true");
});

test("switching roles updates workspace permissions", async ({ page }) => {
  await login(page, "Investigator");

  const roles = page.getByRole("navigation", {
    name: "Demo roles",
  });

  await roles.getByRole("button", {
    name: "Administrator",
    exact: true,
  }).click();

  await expect(
    roles.getByRole("button", {
      name: "Administrator",
      exact: true,
    })
  ).toHaveAttribute("aria-pressed", "true");

  const nav = page.getByRole("navigation", {
    name: "Workspace navigation",
  });

  await expect(
    nav.getByRole("link", { name: "Administration" })
  ).toBeVisible();

  await expect(
    nav.getByRole("link", { name: "Cases", exact: true })
  ).toHaveCount(0);
});

test("exiting demo clears the selected session", async ({ page }) => {
  await login(page, "Auditor");

  await page.getByRole("link", { name: "Exit demo" }).click();

  await expect(page).toHaveURL(/\/demo$/);

  expect(
    await page.evaluate((key) => sessionStorage.getItem(key), SESSION_KEY)
  ).toBeNull();

  await page.goto(BASE);

  await expect(
    page.getByRole("heading", { name: "Select a demo account" })
  ).toBeVisible();
});

test("development fixture remains inaccessible in production", async ({ page }) => {
  const response = await page.goto("/dev-workspace");

  expect(response?.status()).toBe(404);
});
