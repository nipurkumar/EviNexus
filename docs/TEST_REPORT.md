# EviNexus Phase 12 test report

## Environment and results

Tests ran on Debian Linux with system Chromium 156.0.8078.79 at `/usr/bin/chromium`, Python Playwright 1.62.0 and repository Node Playwright 1.65.2. No browser bundles were installed. The Webapp Testing manifest guided the functional browser flows. Break UI guided test-only API fixtures with empty results, a contract-length 255-character filename, a 200-character label, UUIDs and a 64-character SHA-256 value. The fixtures are selected through Playwright interception and require no application toggle.

| Verification | Result |
| --- | --- |
| `alembic upgrade head` and `alembic check` | Passed against disposable PostgreSQL. |
| `ruff check tests/test_{forensic_engine,preservation}.py` | Passed. |
| `EVINEXUS_RUN_INTEGRATION=1 EVINEXUS_RUN_STORAGE_TEST=1 EVINEXUS_RUN_FORENSIC_TEST=1 .venv/bin/pytest -q -rs` | 29 passed, zero failed or skipped. Starlette emitted its existing HTTPX integration deprecation warning. |
| `npm run lint`, `npm run build`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium npm test` | Passed. The build checked TypeScript. Playwright scheduled 25 tests and recorded a passed run with no failed test IDs. |
| `EVI8_BASE_URL=http://localhost:3193 PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium node tests/live-lifecycle.mjs` | First attempt blocked at sign-in. The production build lacked its API rewrite, because the API origin was supplied only at startup. Rebuilt with the API origin configured, then the live rerun passed. |

Backend services were a disposable PostgreSQL 17 and Redis 7.4 Compose project, the existing locally built MinIO executable bound to loopback, and preservation and forensic Celery workers. The forensic database, original-reader and artifact-writer identities used their respective restricted grants. Bootstrap administration was confined to the disposable stack.

## Requirements-to-test traceability

| Requirement | Executed test evidence | Boundary |
| --- | --- | --- |
| Authentication, expiration, rotation and logout | `test_login_rotation_logout_and_expiry`, reset and rate-limit tests, plus the Playwright session gate and idle timer. | Backend used real sessions. The new browser test advanced a controlled clock and asserted removal of workspace content. |
| Five roles and case-level authorization | Backend case-policy, membership, cross-case and report checks. Fixture role-selector test covers presentation for all five roles. | Individual permissions are sampled by workflow. The suite does not exhaust every role-endpoint combination. |
| Investigations, cases and membership | Backend tests create records through the API. Workbench tests create and navigate to investigation and case records and change membership. | Workbench uses the development fixture. |
| Acquisition, hashing, versioned storage and download | `test_broker_verified_storage_download_and_interruption` checks publication, preserved bytes after a newer object version, failure after pinned-version removal and published list/detail equality. | Synthetic content and real versioned object storage. |
| Integrity, mismatch and unknown | Operations and forensic integration tests verify stored bytes and quarantine on confirmed mismatch. Workbench checks distinct mismatch and unknown labels and a pending-to-verified transition. | Synthetic bytes only. A quarantined mismatch cannot produce forensic output. |
| Forensic queue, findings, derived artifacts | `test_real_forensic_dispatch_readonly_storage_and_fencing` exercises a real worker, storage permissions, retries, stale claims and duplicate dispatch. Known-answer unit tests cover parser limits, malformed inputs and streamed SHA-256. | Restricted worker used the local Linux sandbox. No production isolation claim. |
| Custody, audit and reporting | `test_custody_worker_integrity_report_and_queue`, checkpoint and ledger restrictions test, Playwright proposal/cancellation and report confirmation. | Real backend persisted state; browser confirmation tests use fixtures or intercepted responses. |
| Duplicate submissions, interrupted requests and unavailable services | Preservation idempotency, failed broker dispatch and expiry/replacement; forensic duplicate delivery; browser interrupted-upload recovery and readiness state tests. | Broker and worker recovery scenarios are sampled. A production failover was outside scope. |
| Malformed, empty and extreme input | Backend hashing short-read and exact-limit checks, malformed parser inputs, browser empty command center and 320 px max-length evidence details. | The long filename browser scenario renders legitimate response data and checks document overflow. |
| Responsive, keyboard, reduced motion and accessible states | Browser reflow, axe checks, drawer focus restoration, reduced motion, partial data and loading, session denial and service errors. | Linux Chromium. No physical device, Firefox, WebKit or screen reader run. |

The known SHA-256 reference for the live PNG was derived independently using OpenSSL and is pinned in the browser script. The streamed short-read unit test uses the known SHA-256 for `abc` and rejects a fourth byte at a three-byte limit.

Playwright retains traces and screenshots only on failure. The dedicated live runner can save screenshots when supplied a workspace-local failure directory. The first live run captured the unavailable sign-in view. Failure screenshot (retained in private validation records)

Full-limit concurrent uploads, production TLS and exhaustive permission combinations remain outside this test matrix.

## Live browser rerun

The rebuilt production frontend passed the live synthetic lifecycle. Six accounts represented all five roles. The investigator created the investigation and case, an unassigned administrator received 404, and an assigned auditor read audit events but received 403 on report creation. The custodian uploaded the PNG, the preservation worker verified stored bytes, and the browser downloaded the same original after the custody transfer. The analyst produced and downloaded a hashed derived artifact. The investigator published a report, read audit and scoped aggregates, and logged out. The production fixture route returned 404. Only browser sign-in, upload, download and logout were UI actions. The script exercised the other operations using the browser's same-origin API client.

## Final Phases 17–20 regression

The local Git branch is unborn. Application, infrastructure and workflow provenance uses a normalized path-ordered SHA-256 manifest. The commands were `git ls-files --cached --others --exclude-standard -z -- apps infrastructure .github docs/openapi.json .env.example | sort -z | xargs -0 sha256sum` and `sha256sum` of the resulting manifest. The 126-path manifest SHA-256 is `6d7feab0b0097492aac0639c06da66970e68ee74b07b540097e242b32309225b`. This includes the OpenAPI contract and environment template and excludes prose documentation and ignored dependency trees. Current tools included Node 24.22.3, Playwright 1.65.2, system Chromium 156.0.8078.79, Python 3.12 and Docker Compose 2.40.3.

| Scope | Command and result |
| --- | --- |
| Frontend static and build | In `apps/web`, `npm run lint && npm run typecheck && npm run contract:check && npm run build` passed. |
| Chromium | In `apps/web`, `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium npm test` returned **25 passed, 0 failed, 0 skipped** across production-style interception and development fixture projects. |
| Backend static and offline suite | In `apps/api`, `.venv/bin/ruff check src tests` passed and `.venv/bin/pytest -q -rs` returned **17 passed, 0 failed, 15 skipped**, with one Starlette TestClient deprecation warning. The 15 include a newly added database-backed ingress test. No service-dependent Pytest tests passed in this run. |
| Forensic profile | The forensic module collected 11 tests. Ten offline cases passed as part of the 17 and one live worker case skipped. The standalone GNU `sha256sum` checks for empty and `abc` matched known answers. A disposable MinIO component test verified a pinned `abc` version after writing a newer version. A storage-only cold restore preserved both version IDs and both digests. |
| Security checks | The offline trusted-peer and ambiguous-header middleware test passed within Pytest. A separate Python driver called the real rate-limit function against disposable Redis on loopback. Of 20 concurrent requests for one source and account, Redis admitted 8 and throttled 12. Distinct accounts and sources, source ceiling, IPv6 grouping, untrusted peer rejection and a simulated Redis outage matched expected behavior. Database-backed successful sign-in and real nginx traffic remain to be validated. |
| Accessibility and rendering | 24 captures across four Chromium viewports. Nine scoped axe scans reported zero violations. Keyboard focus return and reduced motion were also verified.  |
| Static security | Bandit scanned `apps/api/src` and reported two low-severity warnings, B404 and B603, on use of subprocess in the parser runner. Reviewed the fixed interpreter and module, file descriptor for input, empty environment and timeout. No high or medium warnings were reported. |
| Dependencies | `npm audit --omit=dev --json` reported zero npm production advisories. pip-audit 2.10.0 reported zero known advisories across 58 indexable distributions and skipped the first-party local package. |
| Compose and recovery | Combined `docker compose ... config --quiet` passed. PostgreSQL stack startup and coordinated recovery were blocked. Authenticated Redis and standalone MinIO checks passed outside the combined stack. [Deployment](LOCAL_DEPLOYMENT_VALIDATION.md) · [Recovery](RECOVERY_VALIDATION.md) |

The 30-pass earlier backend integration snapshot and earlier authenticated lifecycle remain historical. Live browser and full Compose rehearsal on the current code, database migration validation, service-dependent audits, and final restored-object checks remain blocked. Synthetic interception and fixture tests do not provide those results.

### Source and publication checks

Reviewed 169 Git-eligible paths for selected private-key, GitHub, AWS, Slack and vendor credential patterns. The scoped scan reported no matches. Seven representative ignore probes passed, and all checked local Markdown paths resolved. The repository has no commits, no staged files and no remotes. The repository index was read-only. A temporary-index dry run (`GIT_INDEX_FILE=/tmp/final-evinexus-index git add -n .`) listed the same 169 paths without staging files. Evidence and credentials were generated only in ignored or temporary paths. These checks apply to this checkout and do not replace review of the exact staged files.

## Phase 21 regression

Fresh backend: 17 passed, 0 failed, 15 service-dependent skips. Fresh Chromium: 25 passed, 0 failed, including 15 existing-build production-project checks and 10 development fixture tests. Frontend static checks, Ruff and Compose validation passed.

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
