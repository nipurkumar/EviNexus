# System architecture

## Deployment

FastAPI is a modular monolith with one versioned REST surface and one PostgreSQL database. The Celery processes share application contracts and run separately. A worker supervisor stages input for a credential-free parser sandbox and validates its output. PostgreSQL owns workflow truth. Redis carries disposable delivery messages. MinIO holds private, version-pinned originals and derived artifacts.

```mermaid
flowchart LR
  Browser --> Edge[Same-origin HTTPS ingress]
  Edge --> Web[Next.js UI]
  Edge --> API[FastAPI /api/v1]
  API --> PG[(PostgreSQL)]
  API --> Store[(Private MinIO)]
  Relay[Outbox relay] --> PG
  Relay --> Broker[(Redis)]
  Broker --> Workers[Celery supervisors]
  Workers --> PG
  Workers --> Store
  Workers --> Sandbox[Isolated parser subprocess]
```

Next.js serves the UI and typed clients generated from FastAPI OpenAPI. Route browser calls directly through the same-origin ingress, including streamed uploads. FastAPI owns sessions and authorization. Return resource identifiers and status URLs for asynchronous operations. Clients poll with backoff. Use cursor paging, UTC timestamps, stable machine-readable errors and a correlation ID. The Phase 2 specification defines routes, wire types and status contracts. [API](API.md)

## Components and ownership

| Module | Owns | Dependencies |
| --- | --- | --- |
| Identity and access | Accounts, sessions, role eligibility and authorization decisions | Case membership read contract |
| Investigations and cases | Hierarchy, memberships, closure, archival, holds | Identity lookup, audit, lifecycle summary |
| Acquisition and vault | Upload attempts, evidence catalog, original version references and downloads | Case policy, storage, custody, integrity, audit |
| Integrity | Verification requests, observations and quarantine decisions | Vault references, storage, case policy, audit, outbox |
| Custody | Current holder and handoff workflow | Evidence identity, case membership, ledger |
| Analysis and artifacts | Jobs, leases, validated results, derived references and provenance | Verified original read contract, policy, storage, outbox, audit |
| Reports | Immutable published snapshots and export | Authorized case, evidence, analysis and custody read contracts |
| Administration | Provisioning, role eligibility and operational configuration | Identity and audit |
| Audit and dispatch | Append-only event streams and durable delivery records | PostgreSQL transaction supplied by caller |

Use module commands and read contracts. Services that enforce permissions consume facts through read interfaces. The workflow coordinator calls domain commands in a shared unit of work. Only the owning module mutates its records. Enforce case scope through foreign keys and scoped joins, including child resources.

```mermaid
flowchart TD
  REST --> Policy[Session and authorization]
  REST --> Commands[Workflow coordinator]
  Policy --> Cases[Investigations and cases]
  Commands --> Cases
  Commands --> Vault[Acquisition and vault]
  Commands --> Custody
  Commands --> Integrity
  Commands --> Analysis
  Commands --> Reports
  Commands --> Admin[Administration]
  Commands --> Shared[Audit and outbox in same transaction]
  Reports --> Views[Scoped read contracts]
```

## Lifecycle state machines

Transitions outside the following edges fail with a conflict. Authorization is applied before state checks. Audit every accepted transition. Parent and child checks take row locks in investigation, case, evidence order where those records participate. Use version preconditions for interactive edits and lock child rows in stable ID order.

| Entity | States and transition guards |
| --- | --- |
| Investigation | `OPEN → CLOSED → ARCHIVED`. Only the investigation owner controls its transitions. Close only after all cases are closed or archived. Archive only once all cases are archived. Reopen a closed investigation with a recorded reason. An archived investigation is terminal in the MVP. |
| Case | `OPEN → CLOSED → ARCHIVED`. Close only after active acquisitions, analysis jobs and handoffs resolve. Reopen a closed case with a reason while the parent is open. Archive a closed case after recording each unavailable or quarantined item and obtaining an assigned auditor’s approval of any unresolved incident. Those items retain their restricted status. Incomplete records remain visible with their history and cannot accept a new attempt. Case archival atomically archives all available evidence in that case. Archived cases remain read-only, with authorized view, verification and hold operations. |
| Evidence | `PENDING → AVAILABLE` after verified acquisition, or `PENDING → INCOMPLETE` when the attempt fails. An explicit new attempt returns `INCOMPLETE → PENDING`. `AVAILABLE → ARCHIVED` at case archival. A bad observation moves available or archived evidence to `UNAVAILABLE` for read failure or `QUARANTINED` for mismatch or confirmed safety concern. An unavailable item can escalate to quarantine. Later read errors leave quarantine in effect. Preserve the previous disposition. Unavailable evidence returns to that disposition after a verified read of the expected version. Quarantine release also requires a custodian review, an independent assigned auditor approval and a matching reverification. Preserve the incident history. An acquisition mismatch has no prior published disposition. Keep that record quarantined for the MVP and require a separate evidence record for any replacement. |
| Acquisition | `CREATED → STREAMING → VERIFYING → COMPLETE`. Disconnect or timeout leads to `INTERRUPTED`. Storage write or verification I/O error leads to `FAILED_PERSISTENCE` after reconciliation. A confirmed byte mismatch leads to `MISMATCH` and quarantines the evidence with the suspect version recorded. Expired unused attempts become `EXPIRED`. Abandoned verification with exhausted transient retries produces FAILED_PERSISTENCE. Terminal failures are immutable. Retry from byte zero under a fresh attempt only after reconciliation. A new submission following a confirmed mismatch requires a separate evidence record. |
| Analysis job | `QUEUED → RUNNING → SUCCEEDED\|UNSUPPORTED\|FAILED\|RETRY_WAIT\|CANCELLED`. A due retry returns to `QUEUED`. Permanent failure, unsupported input and cancellation are terminal. Cancel queued or retrying work on quarantine or requestor revocation and fence running work before publication. A manual rerun creates a new job. |
| Custody transfer | `PROPOSED → ACCEPTED\|DECLINED\|CANCELLED\|EXPIRED`. The current authorized holder proposes a normal handoff. An assigned Custodian can propose recovery for an ineligible holder, with independent Auditor approval. Only the distinct named eligible recipient accepts. The holder remains unchanged until the acceptance transaction updates it. Only one proposal may be open per item. A proposal expires after 24 hours. Initial custody is assigned to the acquiring custodian upon verified publication. If their access was revoked before publication, keep the attempt in VERIFYING with a custody-review reason until a currently authorized custodian accepts responsibility. Record the original actor separately. A review deadline ends the attempt in INTERRUPTED and preserves the completed object for reconciliation. |

Closed cases allow authorized reads and verification but reject acquisition, new analysis and transfers. Active transfer and analysis require available evidence in an open case. Archive preserves the exact original object version and supports verified read-only access. Integrity observations can change availability in any case state. A restored evidence disposition must match the current case archival status.

## Acquisition and data flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as FastAPI
  participant P as PostgreSQL
  participant M as MinIO
  participant W as Verification worker
  B->>A: Create attempt with idempotency key
  A->>P: Reserve evidence ID and attempt key
  B->>A: Stream one file
  A->>M: Upload parts under attempt key
  A->>P: Save streamed hash and size before completing object
  A->>M: Complete multipart upload
  A->>P: Record pinned version and enqueue verification atomically
  W->>M: Read pinned version and hash stored bytes
  W->>P: Commit outcome, custody, audit and outbox
  B->>A: Poll attempt status
```

- Reserve a random attempt-specific object key within a short PostgreSQL transaction. Authorize before accepting bytes. Stream to a versioned private original bucket with bounded multipart buffering. Calculate SHA-256 and size in flight. Record source, operator, server timestamps and any separately declared source hash. Record the multipart upload ID promptly and reconcile abandoned parts.
- Persist the completed stream digest and expected size before finalizing multipart. Pin the resulting storage version. Reconcile a lost completion response by finding the uniquely attributable version under the attempt key and verifying it against the stored digest. Ambiguity stays non-downloadable and goes to operator review. Workers never infer success from ETags or an object listing.
- Successful read-back verification publishes evidence, completes the attempt, appends initial custody and audit, and writes dispatch intents in one transaction. Never hold a database transaction open while transferring bytes. A failure before the final commit leaves a recoverable attempt. Reconcile stale attempts and orphans by recorded key and upload ID before cleanup. Abort unfinished multipart uploads. Preserve completed suspect originals for incident review. Automatic cleanup is limited to incomplete parts and unreferenced derived outputs after the lease and reconciliation grace window.
- Pin immutable object versions for downloads and parser access. Hash and size-check the full version before release. For downloads use protected temporary storage with quotas and guaranteed cleanup so failed verification sends zero evidence bytes. Recheck active session, case membership and availability before returning the validated bytes. Record stream authorization before release in an audit transaction, then append observed completion or disconnect separately. Revocation prevents future requests and cannot recall bytes already released.
- Treat derived output as untrusted. Stage outputs under attempt-specific keys and hash and verify them before atomically publishing a fenced job result and its references. Record parent version and digest, job and attempt IDs, tool and version, config digest, timestamps, output digest, size and type. Duplicate matching is informational, case-local and never merges custody or object identity.

```mermaid
flowchart LR
  Pending --> Stream[Stream and hash]
  Stream --> Verify[Verify persisted version]
  Stream --> Incomplete[Interrupted or failed]
  Incomplete -->|Fresh attempt| Pending
  Verify -->|Matching| Available
  Verify -->|Mismatch| Quarantined
  Verify -->|I/O failure| Incomplete
  Available --> Analysis[Isolated analysis and derived output]
  Available --> Archived
  Available --> Unavailable
  Archived --> Unavailable
  Available --> Quarantined
  Archived --> Quarantined
  Unavailable -->|Mismatch| Quarantined
  Unavailable -->|Verified recovery| Prior[Prior disposition]
  Quarantined -->|Previously published and approved| Prior
```

## Dispatch, concurrency and recovery

Use a transactional outbox. Writing state and publishing straight to Redis leaves a failure window in either order. Polling PostgreSQL jobs directly is viable but would duplicate scheduling and worker orchestration provided by Celery. The relay leases due outbox rows with `FOR UPDATE SKIP LOCKED`, publishes minimal IDs and marks dispatch after broker acknowledgement. A crash after publication may cause redelivery. Redis loss after acknowledgement is recovered by a sweeper that redrives overdue queued jobs from PostgreSQL. Celery results are informational or disabled.

Deduplicate requests by actor, case, operation and idempotency key. Bind keys to canonical request metadata and persist the resource/result. Return the same result after response loss and reject conflicting reuse with 409. Retain request keys for at least seven days and enforce permanent unique domain identifiers. Upload content is bound to a single attempt lease and cannot restart until a fresh attempt is created. Workers claim jobs atomically with lease expiry and a monotonic fencing token. Acknowledge only after a durable outcome. Fence late results and release expired leases through reconciliation. Uniqueness prevents duplicate published results. Retry transient failures up to three times after the first attempt at roughly 5 s, 30 s and 2 min with jitter. Apply a two-minute worker hard deadline per attempt. Do not retry authorization failures, malformed inputs or integrity mismatches automatically. Operators receive explicit stale and exhausted states.

## Decisions

| Decision | Alternative and rationale |
| --- | --- |
| Modular monolith with isolated workers | Independent services would add distributed ownership and coordination before scale requires it. |
| API-mediated streamed upload and verified download | Direct signed URLs would reduce application traffic but complicate revocation and byte verification. |
| Restart interrupted upload | Resumable client sessions add segment integrity and cleanup complexity. |
| Versioned storage plus independent verification | Object metadata alone cannot demonstrate byte equality. Evaluate MinIO retention controls in foundation work. |
| Database-led delivery with outbox | Broker-only truth loses workflow state on broker loss. |
| Signed checkpoints outside primary infrastructure | A local-only chain can be rewritten by privileged operators. External anchoring avoids blockchain overhead. |
