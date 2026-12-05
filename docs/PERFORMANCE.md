# EviNexus Phase 11 performance measurements

The retained optimization batches metadata reads for the authorized evidence-list page. For a 100-row synthetic page, the local API benchmark went from 206 SQL statements to 7. The browser experiment produced no measurable layout or transfer-size improvement and was reverted.

## Environment and method

Debian 13 Linux cloud sandbox on AMD EPYC 9V74 hardware with a two-CPU cgroup quota and 8 GiB cgroup memory limit. Node 24.22.3, Next.js 16.5.0, headless Chromium 156 and disposable PostgreSQL 17 Alpine and Redis 7.4 Alpine. The database and browser traffic stayed on loopback. CPU contention and caches may affect latency. No production traffic or real evidence was used.

- Browser measurements use a production build, 390 × 900 and 1440 × 900 viewports, three fresh contexts at each width, CDP cache disabled, 150 ms simulated latency, 200,000 B/s download and 90,000 B/s upload. Workspace HTTP responses are intercepted with a synthetic session and one page of 100 records. The ready marker is a visible heading on public pages and the hundredth rendered row on the vault. JS and font counts sum encoded resource body bytes observed after fonts settle plus one second. CLS is the largest Layout Instability session window, excluding entries after recent input. There was no CPU throttling, video or device frame trace.
- API measurements use an authenticated FastAPI TestClient against disposable migrated PostgreSQL and Redis. A case contains 1,000 synthetic unpublished records. Record 10 GETs per page size after one warm-up, timing the request and response in-process. SQLAlchemy's `before_cursor_execute` event counts statements including authorization and transaction configuration. The same benchmark checks that two cursor pages have disjoint IDs under the same state filter. The follow-up inserts a fresh case in the same disposable database. Measurements omit a production proxy, WAN and concurrency.
- The local measurement files (retained in private validation records) include the Playwright harness, the temporary Pytest benchmark and raw results. To repeat, build and start the web on localhost:3191 and run the harness with Node from this checkout. For the API, start disposable PostgreSQL and Redis using the development Compose services, migrate to head, set the test environment and loopback connection variables from the API test setup, and copy the harness into `apps/api/tests` for the run. Use a fresh project with synthetic credentials and leave storage integration disabled for this benchmark. [Infrastructure setup](../infrastructure/README.md)

## API measurement

| Evidence rows | SQL statements before → after | Median before → after | Sample ranges before → after |
| --- | ---: | ---: | --- |
| 25 | 56 → 7 | 39.68 → 12.44 ms | 31.76–50.16 → 10.35–17.11 ms |
| 100 | 206 → 7 | 129.00 → 12.40 ms | 99.42–352.94 → 11.61–12.98 ms |

An indexed case query already selected the signed cursor page. The previous projector fetched publication and open-incident metadata separately for every unpublished row, and could also read object and holder for published rows. The new page projector uses one joined read for the returned IDs, after case authorization and cursor selection. It keeps the existing serializer, result order, state filters, pagination and holder fallback. It skips the extra read for an empty page. The measured statement counts apply to the unpublished fixture. Duplicate search and other projections are outside this change.

The filtered 101-row PostgreSQL EXPLAIN used a backward scan of `ix_evidence_case_order` in both runs, at 0.056 and 0.057 ms reported execution. The sample was homogeneous by state, so it establishes neither selective-state performance nor a need for a new index. Leave index selection for a representative state distribution and concurrent plan measurements. No migrations or storage changes were made.

## Browser baseline and font trial

Each time is the median of three runs in milliseconds. The transferred byte counts and CLS were identical within all repeats and between baseline and the trial.

| Screen | Width | JS bytes | Font bytes | CLS | Ready before → trial |
| --- | ---: | ---: | ---: | ---: | ---: |
| Landing | 390 | 157,788 | 29,400 | 0 | 1,498 → 1,544 |
| Sign-in | 390 | 204,776 | 29,400 | 0 | 1,787 → 1,903 |
| Vault | 390 | 274,554 | 69,804 | 0 | 2,378 → 2,245 |
| Landing | 1440 | 157,788 | 29,400 | 0.0057 | 1,573 → 1,681 |
| Sign-in | 1440 | 204,776 | 29,400 | 0 | 1,748 → 1,813 |
| Vault | 1440 | 275,026 | 69,804 | 0 | 2,299 → 2,261 |

The public screens use local Geist, and the vault additionally uses JetBrains Mono. The landing artwork is SVG iconography and CSS, with no raster hero to resize. The desktop landing shift involved the workflow section, adjacent text and nav. A Next.js preload of the installed Latin Geist font left that shift and transfer totals unchanged. Timing moved in both directions, so the preload was reverted. DOM timing and resource bytes do not establish a Web Vitals field result. Lighthouse was unavailable.

The vault's client route performs page filtering and renders at most 100 data rows. The 100-row run exercised rendering and reflow; it did not profile React commit counts or filtering INP. Shared client code, including the workspace shell, mutations, and design primitives, contributes to the route payload. The measurements do not isolate per-module execution cost. The protected session refresh and mutation invalidation paths were reviewed and kept in place. No client caching policy, query authorization or virtual scrolling was changed.

The requested skills were applied to their respective areas. `fix-layout-shift` informed the cold, throttled, two-width browser measurement and preload trial. `animation-performance` and `improve-animations` informed the rendering-cost and motion audit. The scoped CSS transitions and keyframes animate translate, scale and opacity. Evidence rows stay static, keyboard activation and warnings remain immediate, and reduced-motion rules are still in place. Source inspection cannot establish compositor promotion or dropped-frame counts on a phone. The audit covered the sampled routes and did not capture all routes or interaction videos.

## Upload and forensic limits

Evidence intake still hashes ASGI chunks while staging to a temporary file. The staging semaphore allows two spools per API process. MinIO receives 5 MiB parts with one parallel upload per object after the file has been staged. Verification continues to read back the pinned version before publication. Disk-backed staging and single-part concurrency do not establish process RSS or proxy buffering under full-size or concurrent uploads. This run had no MinIO service, so it leaves full upload RSS, throughput, object-store read-back timing and queue throughput unmeasured.

The forensic Celery worker uses concurrency 1, prefetch 1 and 105/120-second soft/hard task limits. The overlay sets one CPU, 640 MiB memory and 160 MiB temporary storage. Preservation uses a separate worker with concurrency 2. A standalone synthetic parser test run passed nine cases in 4.733 seconds shell-observed wall time with 161,724 KiB peak child RSS reported by Python `getrusage`. That includes the Pytest process and describes the test harness, not a Celery worker resource profile. Worker concurrency and isolation were kept as configured.

Frontend lint, the production build and all 23 Chromium Playwright tests passed. Ruff and PostgreSQL migrations passed. Backend tests passed 23 with five skipped, including service-dependent cases. Starlette emitted its existing HTTPX test-client warning. The before/after API benchmark passed separately. [Architecture](ARCHITECTURE.md)

## Finalization scope

No interface optimization changed the measured query path during finalization. The Chromium audit checked layout containment and reduced-motion behavior. It generated no new timings, large-attachment throughput claims or performance comparison. The historical synthetic baseline above remains scoped to its original fixture.
