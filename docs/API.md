# EviNexus REST contract

The machine-readable OpenAPI 3.1 contract defines the wire shapes and operation IDs for frontend integration. In this document, paths are relative to `/api/v1`. Treat permission, state and transaction rules as part of the contract. [OpenAPI](openapi.json) · [Database](DATABASE.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md)

## Implemented operational endpoints in Batch 6A

These endpoints serve infrastructure probes. Restrict readiness and the runtime OpenAPI document to operators at the ingress. Responses carry `Cache-Control: no-store` and a server-issued `X-Correlation-ID`.

| Endpoint | Response |
| --- | --- |
| `GET /health/live` | `200` with `{"status":"alive"}`. No dependency queries. |
| `GET /health/ready` | `200` with `status` set to `ready` and a `dependencies` object when the expected PostgreSQL revision is present, authenticated Redis responds, and versioning is enabled on both configured MinIO buckets. Otherwise `503` with `application/problem+json`, code `DEPENDENCY_UNAVAILABLE` and the dependency states. Each member of `dependencies` is `ready` or `unavailable`. |
| `GET /openapi.json` | `200` with the generated contract for routes the FastAPI process serves. The repository OpenAPI file is the frontend integration contract for the wider design. |

## HTTP and representation

- Use HTTPS and same-origin cookies. Return JSON for structured requests, `application/problem+json` for errors, and binary bodies only for the documented upload and attachment endpoints. Responses in the authenticated API carry `Cache-Control: no-store`. No endpoint returns MinIO keys, version IDs, credentials, password hashes or task lease tokens.
- UUIDs are opaque. UTC timestamps use RFC 3339. Digests are lowercase SHA-256 hex. Text is Unicode plain text with the schema bounds applied after trimming. Reject empty required fields, control characters in public labels or filenames, unknown body properties and unsupported enum values. Filenames are display data. Never use them as paths. Log only the server correlation ID and stable errors. Never echo raw submissions or credentials in errors.
- `201` creates a committed resource, `202` accepts work that remains observable, and `204` carries no body. Resource creation and queued work provide a relative API URL via `Location` when there is a readable resource. It points to a polling endpoint for asynchronous work.
- Lists default to 50 and cap at 100. Use the declared filters and `sort=newest|oldest`. Use creation time plus ID, grant time plus user ID for memberships, result ordinal for findings, sequence for ledger events, and publication time plus ID for report versions. Responses contain `items` and nullable `next_cursor`. Sign cursors with version, endpoint, last sort key, filters, caller, scope and direction. Reject tampered or incompatible cursors with `400`. Re-evaluate authorization on every page. Lists are live views and clients can deduplicate IDs on refresh.
- Versioned mutations require a strong integer `If-Match` value when declared. Missing preconditions return `428`, stale ones return `412`. Membership edits and archive approvals use the case ETag. Read the case again after a membership change. Approval alone does not advance the case version. It binds the specific unresolved incident and case version. Archived cases admit assigned reads, integrity operations, and retention/hold updates.
- Required `Idempotency-Key` values are 1–128 characters. Store a request hash of method, concrete resource path, canonical validated body and any version precondition. In the command transaction reserve the key and persist the receipt. Scope by user, operation and authorized case or deployment. For repeated keys, check current authority before returning the receipt and evaluate the replay before checking an obsolete version. A divergent payload or path with the same key returns `409`. Keys last at least seven days. Upload body transfer and token issuance have separate replay rules.

| HTTP status | Representative code and handling |
| --- | --- |
| 400 | INVALID_REQUEST or INVALID_CURSOR. Correct the request. |
| 401 | AUTH_REQUIRED or INVALID_CREDENTIALS. Refresh session state and sign in if needed. |
| 403 | FORBIDDEN, CSRF_FAILED or FRESH_AUTH_REQUIRED. For visible resources only, except session checks. |
| 404 | NOT_FOUND. Same response for missing or out-of-scope IDs. |
| 409 | STATE_CONFLICT, IDEMPOTENCY_CONFLICT, UPLOAD_IN_PROGRESS, INTEGRITY_MISMATCH or REVIEW_REQUIRED. Fetch current state. |
| 412 / 428 | VERSION_CONFLICT or PRECONDITION_REQUIRED. Fetch the current entity and reapply the intended change. |
| 413 / 415 | UPLOAD_TOO_LARGE or UNSUPPORTED_MEDIA_TYPE. Reject before persistence where possible. |
| 422 | VALIDATION_FAILED. Optional violations identify schema fields and codes without echoing values. |
| 429 / 503 | RATE_LIMITED, UPLOAD_LIMIT_REACHED, STORAGE_UNAVAILABLE or SERVICE_UNAVAILABLE. Respect Retry-After. |
| 500 | INTERNAL_ERROR. Use the correlation ID for diagnosis. |

The error body includes `type` (stable problem URI), `title`, `status`, `code`, `correlation_id` and optional `violations`. Use one server-issued UUID across API and audit correlation. UNAVAILABLE from an evidence read causes zero bytes to be released and returns 503. QUARANTINED or mismatched data fails closed with 409. Redact outside-scope resource IDs from public errors.

## Authentication and administration

`POST /sessions` takes email and password. Validate the Origin even before authentication. Return a server-managed cookie and a CSRF token in the body. `GET /sessions/current` recovers session and CSRF state after refresh and returns idle and absolute deadlines. Issue a fresh CSRF token on session creation and rotation. Derive the token from the presented session secret using a separate server key or use a reproducible signed session-bound token. Store only digests when persisted. Keep the returned CSRF token in memory. Require it and a trusted Origin for authenticated writes, including binary uploads and POST attachments. Rotate session secrets on successful reauthentication. Reauthentication preserves the existing absolute deadline. Use five minutes as the initial fresh-auth window. The client uses native Blob or binary streams for file request and response bodies even when its type generator represents the OpenAPI binary shape as a string. Logout revokes the current session in PostgreSQL and expires the cookie.

Administrators create INVITED accounts and issue separate single-use activation and reset tokens. Issue tokens only after fresh authentication, return the raw token once with a 30-minute expiry and revoke previous unused tokens of that purpose. Deliver through an approved private channel. Token endpoints never write a replay receipt containing a secret. Public activation/reset accept token and a 15–128-character password via JSON body and a trusted Origin. Invalid, expired or replayed tokens receive a generic error. Reset revokes every existing session. Re-enable an account with a password only. Token issuance and status are audit-visible with redacted payloads. Account disablement and privilege changes revoke affected sessions, and users sign in again under the new authority.

Batch 6B serves login, current-session read and logout, reauthentication, activation and reset consumption, and administrator token issuance. Batch 6D adds account invitations, status and eligibility changes, creation grants and transactional session revocation. Token issuance appends a redacted event to the system audit ledger.

## Case and evidence operations

Create investigations with current Investigator eligibility and a global creation grant. Owners create cases and receive the initial Investigator membership in the same transaction. Case lists derive from explicit membership. The investigation's state and title do not confer access to its cases. Role assignment checks current eligibility and rejects self-changes. Close or reopen through transition endpoints. Archive a closed case via the Custodian command using current case and auditor approvals for unresolved incidents. Record active holds and retain restricted states.

| Step | Contract and durable outcome |
| --- | --- |
| Reserve | `POST /cases/{caseId}/acquisitions` accepts one declared file and source metadata. Returns 201 and a CREATED attempt. Acquire an actor slot under lock. At most two uploads per user may be reserved or streaming. A reservation expires after 30 minutes, and the upload must finish by that deadline. |
| Stream | `PUT /acquisitions/{attemptId}/content` accepts only the reserving Custodian through the reserving session and `application/octet-stream`. 256 MiB maximum, single uninterrupted body. Compare actual length to the declared length and any Content-Length. Missing Content-Length is allowed with bounded streaming. Reject ranges, partial resume and content encoding. Use one bounded lease, check authorization again at finalization, and persist hash and size before completing the object. |
| Finalize and poll | A successful PUT queues persisted-byte verification and returns 202 with a status URL. `GET /acquisitions/{attemptId}` is authoritative after a lost response. An identical retry of the HTTP transport should first poll. A second body to a claimed or terminal attempt receives 409 and cannot overwrite a version. There is no client-provided success or hash-as-proof endpoint. |
| Recover | A dropped stream becomes INTERRUPTED, unused reservations EXPIRED, and exhausted storage reconciliation FAILED_PERSISTENCE. A confirmed mismatch produces MISMATCH and quarantines evidence. Reconcile pending resources before allowing `POST /evidence/{evidenceId}/acquisitions` with a fresh key and evidence version. Retry from byte zero. A prepublication mismatch requires a separate evidence record for replacement. |
| Transfer initial custody | If the original Custodian loses authority after the complete stream has been measured, keep verification private and expose a custody-review reason and deadline. Another authorized Custodian can accept responsibility before the deadline. Initial custody records both actors. Timeout preserves any completed object and ends the attempt as INTERRUPTED. |

Authorized download uses `POST /evidence/{evidenceId}/downloads`. The server reads the exact pinned version into bounded temporary storage, records a terminal verification result, rechecks session, membership and availability, and commits authorization audit before sending a 200 attachment with a safe filename. No partial bytes on verification failure. Originals and derived downloads accept no ranges in this version. Derived downloads additionally verify the derived object's digest and parent availability; a failed derived read cannot quarantine the original unless a separate original check fails. Ledger/operational reporting distinguishes authorization from observed successful transport.

Batch 6C serves investigation and case lists and commands, memberships, evidence metadata, acquisition reservations and retry, one-shot upload, initial custody review, and verified original downloads. A download commits its outcome and correlation ID before release. Batch 6D adds general custody transfers, independent recovery and quarantine approvals, asynchronously verified integrity checks, and hash-chained audit streams. The processing API accepts metadata analysis jobs. Phase 7 executes the profile and publishes verified, scoped results. Acquisition commands accept an optional declared MIME type. Analysis jobs expose diagnostics containing the detected signature and MIME, parser versions and warning codes. [Forensic metadata engine](FORENSIC_ENGINE.md)

## Async work, quarantine and custody

Request on-demand verification by evidence ID and poll `/integrity-checks/{checkId}`. A prepublication quarantine with a pinned suspect version can be checked for incident review without making it downloadable. Absence of any pinned object is a state conflict. Only verification of a previously published original can restore availability. A previously published quarantined original is required for a release request. An approved quarantine review schedules a fresh check. Release checks current authority of the distinct reviewer and approver, expected original, open incident and matching bytes in the final transaction. Otherwise preserve the restriction.

Analysts request a bounded, versioned metadata profile with `POST /evidence/{evidenceId}/analysis-jobs`. Results include ID, state, attempt count and terminal code where relevant. Poll the job endpoint with exponential backoff capped at 15 seconds. New work on an already leased profile/input returns a 409. Retrying a failed job creates a fresh resource and uses a new idempotency key. Cancellation is requestor-scoped, fenced and allowed while nonterminal. Parsed findings and derived artifact references appear only when a job succeeds and are subject to authorized reads. No download from a restricted parent. Duplicate candidates are scoped to the case and available published records.

Use proposal and decision endpoints for custody. Accept only by the named eligible recipient before expiry. The proposer can cancel. Where the recorded holder loses authority, a Custodian proposes recovery, an independent assigned Auditor approves it with fresh authentication, and an eligible recipient accepts. Approval validates the current case and evidence and is invalidated by a subsequent authority loss. Preserve custody history and require open case and available evidence for both paths. Ledger list endpoints expose scoped canonical bytes and head references. Verification against a signed checkpoint uses a separately authorized copy of the full external manifest. Case endpoints do not reveal manifests covering other cases.

## Reports and retention

The Investigator creates and edits a bounded report draft in an open case. Publication uses If-Match and an idempotency key and selects up to 100 distinct evidence IDs. Resolve every reference in the same case, assemble a sanitized snapshot with the captured verification status and findings, write a numbered immutable version and audit it in one transaction. Retain snapshots with facts as of publication. Report detail/list show published version metadata, and the authorized download renders that frozen snapshot as escaped offline HTML with no executable script, external assets or original bytes. Published summaries show at most the report version visible to the user. Unpublished draft data is Investigator-only.

Administrators create new retention policy revisions with fresh authentication. Custodians assign a revision, set review dates and place or release holds with a reason. Auditors have read access and may approve unresolved archival incidents. Use the case lock to serialize archival against hold and incident changes. Holds survive archive. Retention does not delete domain records or evidence in the MVP.

## Contract verification for implementation

Generate TypeScript types from the pinned contract and keep generated output in sync through build checks. Test strict request validation, response schemas, case access and CSRF with both authorized and unauthorized actors. Exercise state transitions and retries under concurrent requests. Fault-inject response loss after commit, upload interruption, storage verification failure and stale worker completion using synthetic data. Run cross-case access tests for every nested route and check that scoped URLs cannot be used to bypass the same case policy.

## Live workspace summary and capabilities

`GET /dashboard/summary` returns scoped counts of visible investigations, assigned cases, evidence by availability, analysis jobs by state, and latest completed integrity observations grouped by outcome. A historical match represents the recorded check. Evidence availability remains a separate state. `GET /cases/{caseId}/access` returns the current caller's case permission codes for presentation. Every mutation and attachment independently rechecks authorization in FastAPI.
