# EviNexus web

Phase 5A includes the public landing page, account forms and authenticated workspace shell. Run these commands from this directory with Node.js 20.9+ and npm.

```sh
npm ci
npm run dev
npm run lint
npm run typecheck
npm run contract:check
npm run build
npx playwright install chromium
npm test
```

Use `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium npm test` on Linux if a compatible system Chromium is available. The smoke suite starts local production and development servers on loopback ports 3191 and 3192. Its intercepted API responses are test data confined to the browser tests.

## API connection

Real authentication calls the same-origin `/api/v1` endpoints from the [API specification](../../docs/API.md). For local proxying, set server-only `EVINEXUS_API_ORIGIN` to the trusted API origin before building or running development. Production can route `/api/v1` at the HTTPS ingress instead. Preserve trusted Origin checks and Secure, HttpOnly session cookies at the API. Configure trusted local HTTPS when testing with real Secure cookies. Do not store account tokens, passwords or CSRF values in browser storage. With no API, the forms and workspace show an unavailable state.

The shell gates its view through `GET /sessions/current`. Protected workspace data is loaded from independently authorized API endpoints. The shell uses server-provided capabilities for role and case navigation. Run `npm run contract:generate` after approved OpenAPI changes.

## Development fixture

In a local development server only, set `EVINEXUS_DEV_FIXTURES=1` to open `/dev-workspace`. The page displays a labeled role/session preview with no API requests or session cookies. It provides no access to `/app`. In production it always returns 404.

## Phase 5B workspace

The command center uses a bounded page of cases and scoped reads for the selected case and evidence item. Vault search is local to the current page. State filters, order and cursors come from the API contract. Investigation/case creation uses idempotency keys. Membership updates use the current case version and fresh authentication.

Uploads reserve an attempt before sending a single octet-stream body. If the upload response is lost, the attempt view reads status instead of replaying the body. A permitted retry reserves a fresh attempt. Frontend checks do not replace server authorization, validation or storage verification.

Development fixtures have a separate in-memory repository that resets on reload or role change. Its upload flow models pending verification using only selected file metadata. Live requests never fall back to fixture data.

## Phase 5C evidence workspace

Use the evidence detail tabs to review integrity checks, custody and forensic jobs. The detail view distinguishes the stored evidence lifecycle from the result of an individual hash comparison. A known acquisition attempt links to source details only after the API authorizes both records and the view confirms their relationship. The evidence list contract has no reverse acquisition lookup.

Custody events show bounded actor and reason fields from the canonical envelope when available. The browser does not verify the audit chain. Findings and media types are rendered as text. Inline file previews are excluded. The live workspace supports authorized verified downloads; the development fixture does not download original or derived evidence. The development repository supplies only labeled synthetic observations, custody and parser results.

## Live development and lifecycle check

Create a disposable project with the PostgreSQL, Redis and MinIO services in the root infrastructure guide. Apply Alembic migrations, provision two private versioned buckets and run the preservation worker and its relay. For analysis, provision the separate worker and relay identities and MinIO policies in the [forensic engine guide](../../docs/FORENSIC_ENGINE.md). Start FastAPI with `python -m evinexus`, then build and start Next.js with `EVINEXUS_API_ORIGIN` set to the API origin. Keep database, storage and worker credentials outside the frontend process.

For local Chromium-only testing, use the same literal localhost origin in `EVINEXUS_AUTH_ORIGIN` and the browser URL. The disposable check used `http://localhost:3193` because Chromium accepts Secure cookies on localhost. Production requires HTTPS and an ingress that routes `/api/v1` to FastAPI without changing the browser Origin. Use a streaming ingress with an explicit 256 MiB upload limit in production. The Next.js development rewrite allows the same maximum and may buffer the forwarded request. Production upload behavior at the configured maximum needs an ingress test.

`tests/live-lifecycle.mjs` runs against a real disposable stack with seeded synthetic accounts named investigator, custodian, backup, analyst, admin and auditor at example.test. Assign their global eligibility, give the investigator an investigation creation grant, and use one randomly generated test password. Start both worker types and relays, then run the browser check from `apps/web`.

```sh
EVI8_BASE_URL=http://localhost:3193 PLAYWRIGHT_CHROMIUM_EXECUTABLE=/usr/bin/chromium node tests/live-lifecycle.mjs
```

Supply `EVI8_PASSWORD` through the disposable test environment. The browser checks a completed integrity observation against an independently computed SHA-256 and compares downloaded bytes with the source fixture.
