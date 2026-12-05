# EviNexus portfolio materials

## Resume description

Built EviNexus, a digital evidence and forensic metadata platform with case-scoped access, versioned evidence preservation, SHA-256 verification, custody tracking and isolated background processing.

- Reduced SQL statements for a 100-row evidence page from **206 to 7** by batching related metadata after authorization and cursor selection, measured against a local 1,000-record synthetic case.
- Implemented case-scoped operations and version-pinned preservation with independently reverified SHA-256, custody transitions and derived artifact provenance.
- Ran the current **25-test Chromium suite** and verified the authentication limiter against authenticated Redis on synthetic identities. The earlier full backend and live lifecycle results are historical.

Use the [role-specific career package](CAREER_PACKAGE.md) and the [implementation interview bank](INTERVIEW_GUIDE.md) for tailored applications. The [test report](TEST_REPORT.md) records verification scope.

## Technical interview guide

| Prompt | Talking points and follow-up |
| --- | --- |
| Why a modular monolith? | FastAPI modules share PostgreSQL transactions for business state, audit events and durable jobs. Slow or untrusted work runs separately. Explain where a process boundary pays off and why a distributed service boundary would complicate an atomic custody update. |
| How does authorization work? | A global role limits eligibility; case membership determines actual scope. The API checks permissions on each protected operation. Workers recheck authority before publication. Discuss why hiding a UI button provides no enforcement and why a global administrator lacks automatic case access. |
| How did you design the data model? | Separate acquisition facts, workflows, pinned object versions, publication and custody events. A duplicate finding preserves separate acquisitions and custody streams. Explain bounded pages, the signed cursor and the measured metadata N+1 fix. |
| What does a forensic result establish? | Workers verify input bytes before extracting selected metadata in a no-network Linux subprocess. Signature and extension observations inform review. Declared provenance and EXIF remain source claims. Discuss why broad parser coverage or executing active content would raise the trust burden. |
| How do asynchronous jobs recover? | PostgreSQL records the job durably; the relay sends a minimal ID through Redis. Workers use leases and fences, re-read permissions and tolerate redelivery. Discuss why broker acknowledgement alone cannot certify completion. |
| What happens when storage or the worker fails? | A failed or interrupted acquisition does not publish an original. An exact-version mismatch quarantines the item and blocks unsafe release. A database restore still requires pinned-version reconciliation and independent checkpoint verification before reopening. |
| How tamper-evident is the audit log? | Restrict direct ledger writes, bind events to scope and predecessor, and externally anchor signed prefixes. Explain the trusted boundaries, including what an attacker controlling the unanchored ledger or the signing process could conceal. |
| What would block release? | Full deployment rehearsal, restrictive production ingress and service policies, coordinated object and database recovery, and independent review. The published-format audit is scoped to the local environment. |

## Five-minute demonstration

1. **0:00–0:45** Show the landing page. Explain that the goal is to preserve an original and tell reviewers which checks actually happened.
2. **0:45–1:45** Open the development fixture, choose Investigator and open a case vault. Filter by availability, open the synthetic quarantined item and show its separate latest hash mismatch. Point out the fixture banner before discussing any outcome.
3. **1:45–2:45** Open the workstation evidence and inspect its custody timeline and forensic analysis tab. Explain original versus derived data and refer to the role selector only as a presentation preview.
4. **2:45–4:15** If a private live stack is available, run the [live lifecycle check](../apps/web/README.md#live-development-and-lifecycle-check) with synthetic role accounts. Show upload status, stored-byte verification, a custody transfer, and an authorized original or derived artifact download. The test uses an independently pinned SHA-256 for its generated PNG. If the stack can't be verified, show the [recorded test report](TEST_REPORT.md) and keep fixture statuses labeled.
5. **4:15–5:00** Close with the database benchmark and the remaining recovery and deployment checks. Do not upload real evidence or put private service URLs or credentials on screen.

## Draft GitHub release description

**EviNexus — local evidence lifecycle preview**

This portfolio milestone packages a case-scoped workspace, versioned evidence intake and download verification, custody events, bounded forensic metadata extraction, derived artifacts and immutable report snapshots. The repository includes synthetic browser fixtures and a private Docker setup. An earlier live synthetic workflow ran against local PostgreSQL, Redis, MinIO and workers. Current registry access and Docker disk limits blocked verification of the combined stack. Rehearse before showing a live workflow.

Release notes should link the [changelog](../CHANGELOG.md), [deployment guide](DEPLOYMENT.md), [test report](TEST_REPORT.md) and . The owner approved preparation of these materials under the documented publication scope. This description remains a draft; publishing requires a separate instruction.

## After this milestone

1. Verify the private Compose stack end to end with an approved MinIO image and adequate disk. Repeat the synthetic upload, verification, worker dispatch and authorized download after restarting services.
2. Exercise coordinated PostgreSQL and exact-version object restore with independently held checkpoints. Validate trusted ingress, session transport, resource limits, production credentials and policy enforcement.
3. Extend cross-browser, assistive technology and permission coverage. Measure concurrent full-size synthetic acquisition and worker behavior before publishing performance targets.
4. Obtain independent review before broad access. Keep invasive forensic acquisition and active-content execution outside the proposed roadmap.

## Rehearsal preflight and fallback

Start a private synthetic stack as described in [Deployment](DEPLOYMENT.md). Confirm readiness, roles and the known-answer input digest before recording. Run `EVI8_BASE_URL=<loopback-url> EVI8_PASSWORD=<local-test-password> PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium node tests/live-lifecycle.mjs` from `apps/web` with the documented seeded accounts and disposable services. Then separately demonstrate duplicate candidates and audit verification with synthetic inputs. Stop the live sequence on readiness, role, upload or parser failure. Confirm whether the failing layer is the gateway, database, storage, relay or worker. Use the reviewed fixture screenshots for the walkthrough if the live stack remains unavailable. [Live setup](../apps/web/README.md#live-development-and-lifecycle-check) · [Current rehearsal status](RELEASE_READINESS.md)

## Phase 22 — Public portfolio sandbox

The public synthetic sandbox is deployed at
https://evinexus.vercel.app/demo.

- Five selectable demo roles.
- 35 recorded synthetic forensic records.
- 73 passing manual sandbox checks.
- 49 passing automated browser tests.
- Passing production build, lint, type checking
  and API contract validation.
- Owner-verified laptop-independent accessibility.
- Development fixture unavailable in production.

The public sandbox uses recorded local examination
results and temporary browser-based simulations.
It does not expose the private forensic backend.

The private local deployment and coordinated
recovery results are documented separately.
Production forensic hosting, comprehensive live
acceptance and container redistribution remain
outside the approved release scope.
