/* Run only against a disposable full stack populated with the synthetic role accounts. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chromium, expect } from "@playwright/test";

const baseURL = process.env.EVI8_BASE_URL;
const password = process.env.EVI8_PASSWORD;
assert(baseURL && password && new URL(baseURL).hostname === "localhost");
const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
const image = Buffer.from("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c49444154789c63606060000000040001f61738550000000049454e44ae426082", "hex");
const hash = "c47dd9465c00e9a0c8b85e9ea58d3034a0d23b9cf926113602f3460752a4eb96";

async function signIn(name) {
  const context = await browser.newContext({ baseURL, acceptDownloads: true });
  const page = await context.newPage();
  await page.goto("/sign-in");
  await page.getByLabel("Email address").fill(`${name}@example.test`);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/app(?:\/|$)/, { timeout: 30000 });
  const response = await page.request.get("/api/v1/sessions/current");
  assert.equal(response.status(), 200);
  const session = await response.json();
  const cookie = (await context.cookies()).find((item) => item.name === "__Host-evinexus");
  assert(cookie?.httpOnly && cookie.secure);
  return { page, ...session };
}

async function command(actor, method, path, body, expected, version) {
  // Playwright requests use the browser's actual same-origin cookie jar.
  const response = await actor.page.request.fetch(`/api/v1${path}`, {
    method, data: body, headers: {
      Origin: baseURL, "X-CSRF-Token": actor.csrf_token, "Idempotency-Key": crypto.randomUUID(),
      ...(version ? { "If-Match": `"${version}"` } : {}),
    },
  });
  assert.equal(response.status(), expected, `${method} ${path}: ${response.status()} ${response.status() >= 400 ? await response.text() : ""}`);
  return response;
}

async function poll(actor, url, terminal) {
  let result;
  await expect.poll(async () => {
    const response = await actor.page.request.get(url.startsWith("/api/v1/") ? url : `/api/v1${url}`);
    assert.equal(response.status(), 200);
    result = await response.json();
    return result.state;
  }, { timeout: 90000, intervals: [500, 1000, 2000] }).toBe(terminal);
  return result;
}

try {
  const investigator = await signIn("investigator");
  const custodian = await signIn("custodian");
  const backup = await signIn("backup");
  const analyst = await signIn("analyst");
  const admin = await signIn("admin");
  const auditor = await signIn("auditor");
  const investigation = await (await command(investigator, "POST", "/investigations", { title: "Synthetic live investigation" }, 201)).json();
  let item = await (await command(investigator, "POST", `/investigations/${investigation.id}/cases`, { title: "Synthetic live case" }, 201)).json();
  const path = `/cases/${item.id}`;
  for (const [actor, role] of [[custodian, "EVIDENCE_CUSTODIAN"], [backup, "EVIDENCE_CUSTODIAN"], [analyst, "FORENSIC_ANALYST"], [auditor, "AUDITOR"]]) {
    await command(investigator, "PUT", `${path}/memberships/${actor.user_id}`, { role, reason: "Disposable integration" }, 200, item.version);
    item = await (await command(investigator, "GET", path, undefined, 200)).json();
  }
  await command(admin, "GET", path, undefined, 404);
  await command(auditor, "GET", `${path}/audit-events`, undefined, 200);
  await command(auditor, "POST", `${path}/reports`, { title: "Denied", narrative: "Synthetic", limitations: "Synthetic" }, 403);
  const rejected = await investigator.page.request.post("/api/v1/investigations", {
    headers: { Origin: "https://invalid.example", "X-CSRF-Token": investigator.csrf_token, "Idempotency-Key": crypto.randomUUID() },
    data: { title: "Reject wrong origin" },
  });
  assert.equal(rejected.status(), 403);

  await custodian.page.goto(`/app${path}/acquire`);
  await custodian.page.getByLabel("Evidence label").fill("Synthetic PNG");
  await custodian.page.getByLabel("Declared source").fill("Generated locally");
  await custodian.page.getByLabel("Acquisition method").fill("Browser upload");
  await custodian.page.getByLabel("File", { exact: true }).setInputFiles({ name: "fixture.png", mimeType: "image/png", buffer: image });
  const reservation = custodian.page.waitForResponse((response) => response.url().endsWith("/acquisitions") && response.status() === 201);
  await custodian.page.getByRole("button", { name: "Reserve and upload" }).click();
  const reserved = await (await reservation).json();
  const acquired = await poll(custodian, reserved.status_url, "COMPLETE");
  const evidencePath = `/evidence/${acquired.evidence_id}`;
  const check = await command(investigator, "POST", `${evidencePath}/integrity-checks`, undefined, 202);
  const observation = await poll(investigator, check.headers().location, "COMPLETE");
  assert.equal(observation.outcome, "MATCH");
  assert.equal(observation.observed_sha256, hash);

  const transfer = await (await command(custodian, "POST", `${evidencePath}/custody-transfers`, {
    recipient_id: backup.user_id, reason: "Synthetic handover",
  }, 201)).json();
  await command(backup, "POST", `/custody-transfers/${transfer.id}/decisions`, {
    action: "accept", reason: "Synthetic receipt",
  }, 200, transfer.version);

  await investigator.page.goto(`/app${path}${evidencePath}`);
  const file = investigator.page.waitForEvent("download");
  await investigator.page.getByRole("button", { name: "Download original" }).click();
  const stream = await (await file).createReadStream();
  const blocks = [];
  for await (const block of stream) blocks.push(block);
  assert.deepEqual(Buffer.concat(blocks), image);
  console.log("Browser login, role scoping, upload, stored-byte verification, custody and original download passed.");

  const job = await command(analyst, "POST", `${evidencePath}/analysis-jobs`, { profile: "FILE_METADATA_V1" }, 202);
  const processed = await poll(analyst, job.headers().location, "SUCCEEDED");
  assert.equal(processed.input_sha256, hash);
  const artifacts = await (await command(analyst, "GET", `/analysis-jobs/${processed.id}/derived-artifacts`, undefined, 200)).json();
  assert.equal(artifacts.items.length, 1);
  const bytes = await command(analyst, "POST", `/derived-artifacts/${artifacts.items[0].id}/downloads`, undefined, 200);
  assert.equal(createHash("sha256").update(await bytes.body()).digest("hex"), artifacts.items[0].sha256);
  const draft = await (await command(investigator, "POST", `${path}/reports`, {
    title: "Live synthetic report", narrative: "Generated evidence only", limitations: "Single synthetic fixture",
  }, 201)).json();
  const publication = await command(investigator, "POST", `/reports/${draft.id}/versions`, {
    evidence_ids: [acquired.evidence_id],
  }, 201, draft.version);
  const report = await analyst.page.request.get(`${publication.headers().location}/download`);
  assert.equal(report.status(), 200);
  assert((await report.text()).includes(hash));
  const summary = await (await command(investigator, "GET", "/dashboard/summary", undefined, 200)).json();
  assert(summary.evidence.AVAILABLE >= 1 && summary.latest_integrity.MATCH >= 1 && summary.analysis.SUCCEEDED >= 1);
  const audit = await (await command(investigator, "GET", `${path}/audit-events`, undefined, 200)).json();
  assert(audit.items.some((event) => event.event_type === "ANALYSIS_FINISHED"));
  await investigator.page.getByRole("button", { name: "Sign out" }).click();
  await expect(investigator.page).toHaveURL(/\/sign-in/);
  assert.equal((await investigator.page.request.get("/api/v1/sessions/current")).status(), 401);
  assert.equal((await investigator.page.request.get("/dev-workspace")).status(), 404);
  console.log("Real forensic artifact, published report, aggregate dashboard, ledger and logout passed.");
} catch (error) {
  if (process.env.EVI12_FAILURE_DIR) {
    for (const [index, context] of browser.contexts().entries()) {
      const page = context.pages()[0];
      if (page) await page.screenshot({ path: `${process.env.EVI12_FAILURE_DIR}/live-${index}.png` }).catch(() => {});
    }
  }
  throw error;
} finally {
  await browser.close();
}
