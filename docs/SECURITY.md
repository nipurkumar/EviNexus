# Security architecture

## Accounts and sessions

Provision accounts through a controlled administrator workflow using one-time, expiring activation tokens. Bootstrap the first administrator through a private operator command. Store passwords with Argon2id using unique salts and calibrated parameters. Allow password managers and rate-limit by source, source-account pair and deployment-wide operation with generic login errors. Use a similarly bounded, single-use reset flow. Require fresh authentication for role changes and quarantine approval. Document MFA as a future control before broader exposure.

Issue a random 256-bit session token in a `__Host-` cookie with Secure, HttpOnly, SameSite=Lax and Path=/ attributes. Store only its digest in PostgreSQL with account ID, expiry and revocation data. Use 30 minutes idle and eight hours absolute as initial limits. Rotate on login and privilege change. Revoke on logout, reset, disablement or eligibility change. Validate trusted Origin and a session-bound CSRF token for unsafe browser requests. Apply HTTPS, HSTS, restrictive CSP and no-store for sensitive responses. Keep session material out of logs, URLs and browser storage.

## Case authorization

Global role eligibility limits which roles a person can hold in a case. Each active case membership holds one case role and explicit case scope. Investigator eligibility permits creating an investigation and its initial cases through an explicit creation grant. Creation assigns the creator an Investigator membership. Subsequent case creation requires investigation ownership. Ownership permits administration of the investigation record and creation of its cases while the investigation is open. Existing case access comes from case membership. Global Administrators manage eligibility and accounts but hold no case authority by default. They may act under an independently granted case membership if otherwise eligible. Block self-escalation and audit grants, revocations and role changes. The assigned Investigator manages memberships within globally eligible roles and cannot grant or alter their own case membership.

| Permission | Administrator | Investigator | Forensic Analyst | Evidence Custodian | Auditor |
| --- | --- | --- | --- | --- | --- |
| List, view assigned cases and evidence metadata | — | Yes | Yes | Yes | Yes |
| Create investigation and cases | — | Creation grant or ownership as specified above | — | — | — |
| Edit, close, reopen case and manage memberships | — | Assigned | — | — | — |
| Acquire or retry uploads | — | — | — | Assigned | — |
| Download verified originals | — | Assigned | Assigned | Assigned | — |
| Request analysis and read derived output | — | Read | Run and read | — | — |
| Run integrity verification and read outcomes | — | Verify and read | Read | Verify and read | Verify and read |
| Propose or accept custody transfer | — | — | — | Assigned and transfer-specific | — |
| Review or approve quarantine release | — | — | — | Review | Approve |
| Draft and publish reports | — | Assigned | — | — | — |
| View and export published reports | — | Assigned | Assigned | — | Assigned |
| Review case custody and audit history | — | Assigned | — | Assigned custody only | Assigned |
| Set and release holds or set retention review dates | — | — | — | Assigned with reason | Read |
| Archive closed case | — | — | — | Request | Approve unresolved incidents |
| Manage system accounts, eligible roles and settings | Global | — | — | — | — |

A dash denies the action. Each affirmative cell requires the corresponding active scope plus the architecture's state guards. Evaluate resource IDs using joins to the authorized case for lists, detail, exports and background requests. Treat cross-case and missing IDs consistently. Check policy on every request, and again before sensitive stream release and job publication. On permission revocation, cancel affected queued analysis jobs and fence running jobs before publication. System verification and approved recovery operations act under dedicated service identities. Archive and retention policy cannot erase data in the MVP. The person approving quarantine release must differ from the reviewer, and the final transaction verifies both parties' current authority.

## Trust boundaries and service identities

```mermaid
flowchart LR
  subgraph Client[Untrusted client]
    User[Browser and submitted bytes]
  end
  subgraph Edge[Public HTTPS boundary]
    Gateway[Ingress]
  end
  subgraph Private[Private application network]
    API[Next.js and FastAPI]
    Ops[Relay and worker supervisor]
    MQ[(Redis)]
  end
  subgraph Data[Private persistence boundary]
    PG[(PostgreSQL)]
    OS[(Versioned MinIO)]
  end
  subgraph Isolated[Parser sandbox]
    Parse[No network or credentials]
  end
  subgraph External[Separate operational trust domain]
    Anchor[Signed checkpoints and protected backups]
  end
  User --> Gateway --> API
  API --> PG
  API --> OS
  Ops --> PG
  Ops --> OS
  Ops --> MQ
  Ops -->|Bounded staged bytes| Parse
  Parse -->|Bounded untrusted output| Ops
  PG -->|Ledger heads and backups via separate operators| Anchor
  OS -->|Version-aware backups| Anchor
```

| Identity | Allowed capability |
| --- | --- |
| Web | Render UI and typed requests. No database, broker or storage credentials. |
| API | Scoped domain transactions, append procedures, original upload and versioned reads. No original version delete or bucket administration. |
| Relay | Lease dispatch rows and publish minimal IDs. No object or session access. |
| Worker supervisor | Claim permitted jobs, read pinned originals, write derived objects, and finalize through scoped database procedures. No original write or delete. |
| Parser | Read-only staged input and quota-controlled scratch/output. No credentials, network, elevated capabilities or host mounts. |
| Migration, backup and checkpoint operators | Separate identities for schema changes, protected backups and read-only ledger verification. Store signing credentials outside the primary database. |

Use TLS for remote service connections, network ACLs, bucket versioning and scoped identities. Keep Redis private and accept JSON-only tasks. Treat broker messages as hints and validate every job against PostgreSQL. Bound parser wall time, CPU, memory, output and temporary storage. Enforce allowlisted formats, no recursive archive expansion, no embedded active content and no automatic execution. Use generated storage keys and sanitized attachment filenames. Serve originals as attachments with `nosniff` and no inline preview. Validate parser output against explicit schemas before display.

## Threat model

| Threat | Planned control and verification | Residual risk |
| --- | --- | --- |
| Untrusted upload, path traversal or resource exhaustion | Generated keys, byte/time/concurrency limits, signature checks, sandbox quotas. Test traversal labels, oversize and stalled synthetic streams. | An authorized user can still consume their permitted budget. |
| Account compromise or CSRF | Rate limits, revocation, CSRF/Origin checks and narrow roles. Verify session rotation, replay rejection and grant changes. | A stolen live session can exercise its assigned authority before revocation. |
| Authorization bypass | Default deny, case-scoped joins, per-operation decisions and worker fencing. Test every matrix row against foreign case IDs and revoked membership. | Policy bugs require review and regression tests. |
| Object storage compromise | Exact version plus hash/size read-back, private access, no runtime delete and separately protected backups. Simulate a missing version and modified synthetic bytes. | Storage compromise can deny access or disclose bytes. Joint compromise of storage and reference records requires external evidence to detect. |
| Parser exploitation | Credential-free process with no egress, read-only input and bounded resources. Verify denial of network and out-of-scope file access with benign probes. | Sandbox and host escape remain possible. |
| Audit tampering | Append procedures, restricted grants and externally signed checkpoints. Verify edit, reorder and truncation detection. | Privileged compromise can forge unanchored history or suppress events. |
| Sensitive log or report exposure | Redact credentials, source details and parser output from operational logs, serialize report fields explicitly, and authorize each export. Check synthetic secrets never reach logs. | Published exports can be redistributed by authorized recipients. |

## Custody and audit integrity

Maintain separate per-evidence custody chains and scoped audit chains. Use case audit streams and a separate system stream. Append the event with sequence, previous digest, scope, event type, actor or service identity, server UTC time, correlation ID, evidence and version references, and allowlisted state changes in the same PostgreSQL transaction as the domain mutation. Record rejected security operations independently with redacted data. Acquire stream head locks in deterministic order and enforce unique stream/sequence. Use fixed-schema canonical JSON via RFC 8785, UTC timestamps with fixed format, explicit schema version and no floating-point values. Compute SHA-256 over a canonical envelope containing a chain domain separator and the previous hash. Use a defined zero digest for genesis. Runtime roles have no direct update, truncate or delete rights over events. Restricted append procedures own mutation and schema operators are separate.

At least daily and before restoration or release assessment, a separate verifier checks history against the previous trusted checkpoint and signs the stream IDs, counts, head digests, timestamp and deployment ID with an externally controlled key. Store signed manifests in independently protected storage, with verification keys kept separately. Verification checks signatures, sequence gaps, payload digests, head hashes and missing streams against trusted manifests. Changes beyond the latest anchor, events never recorded and coordinated compromise of signing and storage remain limitations. Custody records document declared and observed events, including handoffs, without establishing the physical history before submission.

## Retention, backup and recovery

Case policy records review dates, archival decisions and holds. Holds prevent disposition, including in archived cases. Preserve original versions, committed derived artifacts and ledger records during the MVP. Expire abandoned multipart parts and reconciled, unreferenced derived stages under separate cleanup permissions. Protect backups and temporary read buffers as evidence. Define backup rotation and enforce holds on relevant backup generations before any expiry.

Back up PostgreSQL with point-in-time recovery and retain version-aware MinIO backups with exact source version mappings and digests. Capture a coordinated recovery manifest containing the PostgreSQL recovery point, referenced object set and matching signed ledger checkpoints. Encrypt backups, keep an independent copy outside the primary storage failure domain and restrict restore access. Initial test targets are RPO at most 24 hours and RTO at most four hours on the synthetic MVP dataset.

Restore into an isolated environment. Verify the external checkpoint, reconcile every referenced version and hash, and preserve incident states for missing or mismatched objects. Where version IDs change, record a verified, audited mapping with historical references intact. Revoke restored sessions, reconcile jobs and outbox from database state, and rebuild Redis delivery. Reopen only after explicit operator review of ledger integrity, access controls and unresolved records. Exercise and time a restore before release.

## Phase 2 enforcement details

The fixed role catalog is migration-controlled. Case memberships grant one eligible role per case. Disablement and role revocation invalidate affected sessions and fence jobs in the domain transaction. Grant and review commands use case and evidence locks plus fresh authorization before protected state changes. A case with no active Investigator requires audited membership recovery. Administrative status alone cannot supply case access.

Controlled custody recovery preserves the historical holder if that user loses access. A Custodian initiates, an independent assigned Auditor approves with fresh authentication, and a distinct eligible recipient accepts. Audit captures all actors. For archival use incident-specific approvals tied to the current case version. Refuse missing or stale approvals. Holds survive archive and apply to evidence and backups.

Use Phase 2's exact cookie name, session deadlines, Origin checks and CSRF header in the typed client. A fresh-auth password check rotates the session without extending its absolute deadline. Both activation and reset tokens are one-time secrets. Do not persist token issuance in generic idempotency receipts.

The database owner is distinct from the API, relay and worker identities. Lock ledger heads within the workflow transaction and preserve the canonical payload bytes. The worker must possess a current database fence and satisfy the current authorization rules to publish. A broker message cannot authorize a job. SQL grants and composite references defend separate layers from application case checks.

[Database design](DATABASE.md) · [API contract](API.md)

### Batch 6D validation boundaries

Ledger privilege checks prevent runtime updates and deletes. Scoped append procedures allocate the next sequence and hash the canonical bytes in one transaction. Readers recompute event hashes, and the independent checkpoint tool verifies signed historical prefixes. Local ledger access does not define whether a manifest was securely retained in a separate trust domain. Production service credentials, TLS, external signing key management, and protected checkpoint retention need deployment validation.

## Phase 13 validation and deployment limits

Audit and custody reads bind the canonical event's domain, scope, deployment and schema version to the authorized stream before disclosure. Checkpoint export verifies the sampled stream prefixes before writing a manifest. Import verifies the signature and each stated prefix against its stream binding. A checkpoint indexes the supplied signed prefix. Comparing a new manifest with the independently retained prior manifest remains an operator responsibility. Paginated reads do not verify the complete chain or independently attest a checkpoint.

Local tests exercised concurrent appends and detected modified, missing and reordered synthetic event copies and a correctly signed manifest with the wrong head. A logical PostgreSQL restore verified the source manifest and pinned references in the restored database. Production ingress, least-privilege API and preservation storage credentials, independent checkpoint custody, point-in-time recovery and version-aware object restoration remain deployment validation.

## Trusted ingress and abuse controls

The Compose gateway replaces claimed forwarding identity with the client address it observes. The API accepts the dedicated field from its configured socket peer only. Other peers receive a generic denial except GET liveness/readiness through the API container loopback. Host development without a trusted gateway uses the socket address and must remain private. Redis atomically applies the operation, source and source-subject budgets to prevent one client from exhausting a global quota for a named account. IPv6 source buckets group by /64. If Redis is unavailable, authentication fails closed. Production HTTPS, upstream peer attribution and private diagnostics are open validation gates. [Deployment](DEPLOYMENT.md) · [Release readiness](RELEASE_READINESS.md)
