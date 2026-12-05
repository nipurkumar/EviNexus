import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const problem = {
  type: "about:blank",
  title: "Authentication required",
  status: 401,
  code: "AUTH_REQUIRED",
};
const json = "application/json";
const problemJson = "application/problem+json";
const session = {
  user_id: "b970efd7-9c3a-4709-8c36-cd3f5fe67115",
  csrf_token: "csrf-for-test",
  authenticated_at: "2025-01-01T00:00:00Z",
  idle_expires_at: "2030-01-01T01:00:00Z",
  absolute_expires_at: "2030-01-01T01:30:00Z",
};

test("landing is accessible and reflows at 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Digital Evidence.Verified Integrity.");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
  const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations).toEqual([]);
});

test("sign-in validates without making a request and has accessible errors", async ({ page }) => {
  let posts = 0;
  await page.route("**/api/v1/sessions", (route) => { posts++; return route.abort(); });
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Check the highlighted fields");
  await expect(page.getByRole("main").getByRole("alert").locator("..")).toBeFocused();
  expect(posts).toBe(0);
  const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations).toEqual([]);
});

test("an unavailable API cannot create a session or display the workspace", async ({ page }) => {
  await page.route("**/api/v1/sessions", (route) => route.fulfill({ status: 503 }));
  await page.goto("/sign-in");
  await page.getByLabel("Email address").fill("analyst@example.com");
  await page.getByLabel("Password", { exact: true }).fill("example-test-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("authentication service is unavailable");
  await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
  await expect(page.getByLabel("Email address")).toHaveValue("analyst@example.com");
  await expect(page).toHaveURL(/\/sign-in$/);
});

test("a 401 prevents a direct workspace visit", async ({ page }) => {
  await page.route("**/api/v1/sessions/current", (route) =>
    route.fulfill({ status: 401, contentType: problemJson, json: problem }));
  await page.goto("/app/account");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fapp%2Faccount$/);
  await expect(page.getByRole("heading", { name: "Current session" })).toHaveCount(0);
});

test("workspace uses contract session and CSRF headers and supports mobile keyboard navigation", async ({ page }) => {
  let signedOut = false;
  await page.setViewportSize({ width: 390, height: 840 });
  await page.route("**/api/v1/sessions/current", async (route) => {
    if (route.request().method() === "DELETE") {
      expect(route.request().headers()["x-csrf-token"]).toBe(session.csrf_token);
      signedOut = true;
      await route.fulfill({ status: 204 });
    } else {
      await route.fulfill(signedOut
        ? { status: 401, contentType: problemJson, json: problem }
        : { status: 200, contentType: json, json: session });
    }
  });
  await page.goto("/app");
  await expect(page.getByRole("heading", { name: "Command center" })).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("dialog", { name: "Workspace" })).toBeVisible();
  const audit = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(audit.violations).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeFocused();
  await page.getByRole("link", { name: "View account" }).click();
  await expect(page.getByRole("heading", { name: "Current session" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in/);
  expect(signedOut).toBe(true);
});

test("account activation sends the token only in the JSON body", async ({ page }) => {
  await page.route("**/api/v1/account-activations", async (route) => {
    expect(route.request().postDataJSON()).toEqual({ token: "test-invite", password: "example-long-password" });
    expect(route.request().url()).not.toContain("test-invite");
    await route.fulfill({ status: 204 });
  });
  await page.goto("/activate");
  await page.getByLabel("Account token").fill("test-invite");
  await page.getByLabel("New password").fill("example-long-password");
  await page.getByRole("button", { name: "Activate account" }).click();
  await expect(page.getByRole("status")).toHaveText("Your account is active.");
});

test("production fixture route is absent even when its opt-in is set", async ({ request }) => {
  const response = await request.get("/dev-workspace?role=administrator");
  expect(response.status()).toBe(404);
  expect(await response.text()).not.toContain("Synthetic role and session display only.");
});

test("login response alone does not open the workspace without a confirmed session", async ({ page }) => {
  await page.route("**/api/v1/sessions", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({
      email: "analyst@example.com", password: "example-test-password",
    });
    await route.fulfill({ status: 201, contentType: json, json: session });
  });
  await page.route("**/api/v1/sessions/current", (route) =>
    route.fulfill({ status: 401, contentType: problemJson, json: problem }));
  await page.goto("/sign-in");
  await page.getByLabel("Email address").fill("analyst@example.com");
  await page.getByLabel("Password", { exact: true }).fill("example-test-password");
  const confirmation = page.waitForResponse("**/api/v1/sessions/current");
  await page.getByRole("button", { name: "Sign in" }).click();
  await confirmation;
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByRole("heading", { name: "Command center" })).toHaveCount(0);
});

test("password reset keeps rejected tokens out of displayed errors", async ({ page }) => {
  await page.route("**/api/v1/password-resets", (route) =>
    route.fulfill({ status: 422, contentType: problemJson, json: { ...problem, status: 422, code: "INVALID_TOKEN" } }));
  await page.goto("/reset-password");
  await page.getByLabel("Account token").fill("rejected-test-token");
  await page.getByLabel("New password").fill("example-long-password");
  await page.getByRole("button", { name: "Reset password" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("Ask your administrator for a replacement");
  await expect(page.getByRole("main").getByRole("alert")).not.toContainText("rejected-test-token");
  await expect(page.getByLabel("Account token")).toHaveValue("");
});

test("real-path upload separates measured bytes from preservation and checks an interruption", async ({ page }) => {
  const caseId = "b970efd7-9c3a-4709-8c36-cd3f5fe67120";
  const attemptId = "b970efd7-9c3a-4709-8c36-cd3f5fe67121";
  const evidenceId = "b970efd7-9c3a-4709-8c36-cd3f5fe67122";
  const caseRow = { id: caseId, state: "OPEN", title: "Contract case", version: 1, created_at: session.authenticated_at };
  const attempt = { id: attemptId, state: "CREATED", evidence_id: evidenceId, filename: "upload.txt",
    expires_at: session.idle_expires_at, updated_at: session.authenticated_at };
  let uploads = 0;
  let finishUpload!: () => void;
  const releaseUpload = new Promise<void>((resolve) => { finishUpload = resolve; });
  await page.addInitScript(() => {
    const send = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (body) {
      if (this.upload.onprogress) {
        const emitProgress = (event: Event) => this.upload.dispatchEvent(new ProgressEvent("progress", {
          lengthComputable: true, loaded: (event as CustomEvent<number>).detail, total: 4,
        }));
        window.addEventListener("test-upload-progress", emitProgress);
        this.addEventListener("loadend", () => window.removeEventListener("test-upload-progress", emitProgress), { once: true });
      }
      return send.call(this, body);
    };
  });
  await page.route(`**/api/v1/cases/${caseId}/access`, (route) => route.fulfill({ json: { permissions: ["evidence.acquire"] } }));
  await page.route("**/api/v1/sessions/current", (route) => route.fulfill({ json: session }));
  await page.route(`**/api/v1/cases/${caseId}`, (route) => route.fulfill({ json: caseRow }));
  await page.route("**/api/v1/cases?*", (route) => route.fulfill({ json: { items: [caseRow], next_cursor: null } }));
  await page.route(`**/api/v1/cases/${caseId}/acquisitions`, (route) => {
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(route.request().headers()["x-csrf-token"]).toBe(session.csrf_token);
    expect(route.request().postDataJSON()).toMatchObject({ declared_source: "Synthetic test source", declared_size_bytes: 4 });
    return route.fulfill({ status: 201, json: attempt });
  });
  await page.route(`**/api/v1/acquisitions/${attemptId}/content`, async (route) => {
    uploads++;
    expect(route.request().method()).toBe("PUT");
    expect(route.request().headers()["content-type"]).toBe("application/octet-stream");
    expect(route.request().postDataBuffer()?.toString()).toBe("data");
    await releaseUpload;
    return route.abort();
  });
  await page.route(`**/api/v1/acquisitions/${attemptId}`, (route) => route.fulfill({ json: { ...attempt, state: "INTERRUPTED" } }));
  await page.route(`**/api/v1/evidence/${evidenceId}`, (route) =>
    route.fulfill({ json: { id: evidenceId, case_id: caseId, state: "INCOMPLETE" } }));
  await page.goto(`/app/cases/${caseId}/acquire`);
  await page.getByLabel("Evidence label").fill("Upload test");
  await page.getByLabel("Declared source").fill("Synthetic test source");
  await page.getByLabel("Acquisition method").fill("Manual");
  await page.getByLabel("File", { exact: true }).setInputFiles({
    name: "upload.txt", mimeType: "text/plain", buffer: Buffer.from("data"),
  });
  try {
    const requestSent = page.waitForRequest(`**/api/v1/acquisitions/${attemptId}/content`);
    await page.getByRole("button", { name: "Reserve and upload" }).click();
    await requestSent;
    const progress = page.getByRole("progressbar", { name: "File bytes sent" });
    await expect(page.getByRole("status").filter({ hasText: "Transfer progress may be unavailable" })).toBeVisible();
    await expect(progress).toHaveCount(0);
    await page.evaluate(() => window.dispatchEvent(new CustomEvent("test-upload-progress", { detail: 2 })));
    await expect(progress).toHaveAttribute("value", "2");
    await expect(progress).toHaveAttribute("aria-valuetext", "2 B of 4 B");
    await page.evaluate(() => window.dispatchEvent(new CustomEvent("test-upload-progress", { detail: 4 })));
    await expect(progress).toHaveAttribute("value", "4");
    await expect(page.getByText("File bytes sent. Waiting for server status…")).toBeVisible();
    await expect(page.getByText("The server confirmed acquisition completion.")).toHaveCount(0);
  } finally {
    finishUpload();
  }
  await expect(page.getByText("Interrupted", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Prepare fresh attempt" })).toBeVisible();
  expect(uploads).toBe(1);
});

test("landing accent respects reduced motion and the sign-in action is immediately visible", async ({ page }) => {
  await page.goto("/");
  const mark = page.locator("#workflow header svg");
  const action = page.getByRole("main").getByRole("link", { name: "Sign in" });
  await expect(mark).toHaveCSS("animation-name", "workflow-mark-in");
  await expect(action).toBeVisible();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(mark).toHaveCSS("animation-name", "none");
  await expect(action).toBeVisible();
});

test("case report publication requires confirmation and uses the draft version", async ({ page }) => {
  const caseId = "b970efd7-9c3a-4709-8c36-cd3f5fe67120";
  const reportId = "b970efd7-9c3a-4709-8c36-cd3f5fe67121";
  let published = false;
  const report = { id: reportId, case_id: caseId, title: "Synthetic report", version: 3 };
  await page.route("**/api/v1/sessions/current", (route) => route.fulfill({ json: session }));
  await page.route(`**/api/v1/cases/${caseId}`, (route) => route.fulfill({ json: { id: caseId, state: "OPEN" } }));
  await page.route(`**/api/v1/cases/${caseId}/reports?*`, (route) => route.fulfill({ json: { items: [report], next_cursor: null } }));
  await page.route(`**/api/v1/reports/${reportId}/draft`, (route) =>
    route.fulfill({ json: { ...report, narrative: "Recorded hash matched", limitations: "Source identity not assessed" } }));
  await page.route(`**/api/v1/reports/${reportId}/versions?*`, (route) =>
    route.fulfill({ json: { items: published ? [{ id: reportId, number: 1, published_at: session.authenticated_at, sha256: "a".repeat(64) }] : [], next_cursor: null } }));
  await page.route(`**/api/v1/reports/${reportId}/versions`, (route) => {
    expect(route.request().headers()["if-match"]).toBe('"3"');
    expect(route.request().headers()["x-csrf-token"]).toBe(session.csrf_token);
    expect(route.request().postDataJSON()).toEqual({ evidence_ids: [caseId] });
    published = true;
    return route.fulfill({ status: 201, json: { number: 1 } });
  });
  await page.goto(`/app/cases/${caseId}/reports`);
  await page.getByRole("button", { name: "Synthetic report" }).click();
  await expect(page.getByText("Source identity not assessed")).toBeVisible();
  await page.getByLabel("Case evidence IDs (comma separated)").fill(caseId);
  await page.getByRole("button", { name: "Review publish report" }).click();
  await page.getByRole("button", { name: "Publish report", exact: true }).click();
  expect(published).toBe(false);
  await page.getByRole("alertdialog").getByRole("button", { name: "Confirm change" }).click();
  await expect(page.getByText(/Published version 1/)).toBeVisible();
});

test("administration renders backend readiness and refreshes after recovery", async ({ page }) => {
  await page.route("**/api/v1/sessions/current", (route) => route.fulfill({ json: session }));
  await page.route("**/api/v1/admin/users?*", (route) => route.fulfill({ json: { items: [], next_cursor: null } }));
  let restored = false;
  await page.route("**/api/v1/health/ready", (route) => route.fulfill({
    status: restored ? 200 : 503,
    json: { dependencies: { postgresql: "ready", redis: restored ? "ready" : "unavailable", minio: "ready" } },
  }));
  await page.goto("/app/administration");
  const readiness = page.locator("section").filter({ has: page.getByRole("heading", { name: "Service readiness", exact: true }) }).last();
  await expect(readiness.getByText("unavailable", { exact: true })).toBeVisible();
  restored = true;
  await readiness.getByRole("button", { name: "Refresh readiness" }).click();
  await expect(readiness.getByText("ready", { exact: true })).toHaveCount(3);
});

test("idle expiration removes the open protected workspace without a user action", async ({ page }) => {
  const now = new Date("2026-01-01T00:00:00Z");
  await page.clock.install({ time: now });
  await page.route("**/api/v1/sessions/current", (route) => route.fulfill({
    json: { ...session, idle_expires_at: "2026-01-01T00:01:00Z" },
  }));
  await page.route("**/api/v1/dashboard/summary", (route) => route.fulfill({ json: {
    investigations: 0, cases: 0, evidence: {}, latest_integrity: {}, analysis: {},
  } }));
  await page.route("**/api/v1/cases?*", (route) => route.fulfill({ json: { items: [], next_cursor: null } }));
  await page.route("**/api/v1/investigations?*", (route) => route.fulfill({ json: { items: [], next_cursor: null } }));
  await page.goto("/app");
  await expect(page.getByText("No assigned cases on the current page.")).toBeVisible();
  await page.clock.fastForward(61_000);
  await expect(page).toHaveURL(/\/sign-in/);
  await expect(page.getByRole("heading", { name: "Command center" })).toHaveCount(0);
});

test("narrow evidence detail keeps long technical values readable when checks fail", async ({ page }) => {
  const caseId = "b970efd7-9c3a-4709-8c36-cd3f5fe67120";
  const evidenceId = "b970efd7-9c3a-4709-8c36-cd3f5fe67122";
  const attemptId = "b970efd7-9c3a-4709-8c36-cd3f5fe67123";
  const filename = "WorkstationExport".repeat(15).slice(0, 251) + ".png";
  const digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
  let release!: () => void;
  const gated = new Promise<void>((resolve) => { release = resolve; });
  await page.setViewportSize({ width: 320, height: 800 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/v1/sessions/current", (route) => route.fulfill({ json: session }));
  await page.route(`**/api/v1/cases/${caseId}/access`, (route) => route.fulfill({ json: { permissions: [] } }));
  await page.route(`**/api/v1/evidence/${evidenceId}`, (route) => route.fulfill({ json: {
    id: evidenceId, case_id: caseId, label: filename.slice(0, 200), version: 1,
    state: "AVAILABLE", sha256: digest, size_bytes: 3, created_at: session.authenticated_at,
  } }));
  await page.route(`**/api/v1/acquisitions/${attemptId}`, (route) => route.fulfill({ json: {
    id: attemptId, actor_id: session.user_id, evidence_id: evidenceId, filename, state: "COMPLETE",
    declared_source: "Synthetic workstation", method: "Export", notes: null, declared_sha256: null,
  } }));
  await page.route(`**/api/v1/evidence/${evidenceId}/integrity-checks?*`, async (route) => {
    await gated;
    await route.fulfill({ status: 503, contentType: problemJson,
      json: { ...problem, title: "Unavailable", status: 503, code: "SERVICE_UNAVAILABLE" } });
  });
  try {
    await page.goto(`/app/cases/${caseId}/evidence/${evidenceId}?attempt=${attemptId}`);
    await expect(page.getByText("Loading check status…")).toBeVisible();
    await expect(page.getByText(filename, { exact: true })).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByText("Checks could not be loaded.")).toBeVisible();
  await expect(page.getByText(digest, { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Download original" })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
});
