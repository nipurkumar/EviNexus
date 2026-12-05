# PostgreSQL design

This is the Phase 2 schema specification. It defines logical fields and database invariants for later Alembic revisions. [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md) · [API](API.md)

## Conventions

Use a supported PostgreSQL major version and pin it before migrations. Generate opaque UUIDv4 resource IDs on the server. Use `timestamptz` for instants, run database sessions in UTC, and serialize instants as RFC 3339 UTC. Use database-generated creation and transition times. Initialize row versions at one and increment on relevant mutations. Use `bigint` for byte lengths, counters and fencing tokens. Use `bytea` with exactly 32 bytes for SHA-256 and lowercase 64-character hex at the API boundary. Required columns are non-null unless marked `?`. Each table has the stated primary key, or a UUID `id` primary key when omitted. FK deletion is RESTRICT unless explicitly stated. Keep durable identities and historical facts after users are disabled. Use text with named CHECK constraints for bounded states and codes.

Index every FK whose leading columns are not covered by a primary key, unique constraint or stated index. Use explicit composite unique keys for scoped FK targets, such as `evidence(case_id,id)`. Require child FKs to carry the same case, evidence, or job identifier when a row references multiple related resources. Scoped keys repeat immutable ancestry only where needed to prevent mismatched references. Other projections are derived through joins. Ordinary B-tree timestamp list indexes end in ID as the tie-breaker.

## Identity and case structure

| Table | Fields and relationships | Keys, checks and access indexes |
| --- | --- | --- |
| users | normalized email, password_hash?, status, created_at, row_version | Unique normalized email. INVITED has no password, ACTIVE requires one, DISABLED has no login access. |
| roles | code, scope | PK code. GLOBAL for ADMINISTRATOR, CASE for INVESTIGATOR, FORENSIC_ANALYST, EVIDENCE_CUSTODIAN, AUDITOR. |
| permissions | code, scope | PK code. Fixed operation catalog, maintained by migrations. |
| role_permissions | role_code FK, permission_code FK, scope | Composite PK role/permission. Composite FKs enforce matching scope. No runtime role-editing UI. |
| user_role_eligibilities | user_id FK, role_code FK, granted_at, granted_by FK?, revoked_at?, revoked_by FK? | PK id with partial unique user/role while unrevoked. Bootstrap alone permits a null grantor. Effective authority additionally requires an ACTIVE user. |
| investigation_creation_grants | user_id FK, issued_by FK, issued_at, revoked_at? | Partial unique active grant per user. Requires current Investigator eligibility at use. |
| sessions | user_id FK, token_digest, csrf_digest, created_at, authenticated_at, last_seen_at, absolute_expires_at, revoked_at? | Unique token digest. Check ordered times, and index live sessions by user. Idle expiry derives from last_seen_at. |
| account_tokens | user_id FK, secret_digest, purpose, created_at, expires_at, consumed_at?, revoked_at? | Unique digest. INVITE or RESET. Index user/purpose/expiry. Rotate pending tokens and consume under the account lock. |
| investigations | owner_id FK, title, description?, state, created_at, updated_at, row_version | Index owner and state by created_at/id. State OPEN, CLOSED or ARCHIVED. |
| cases | investigation_id FK, title, description?, state, created_at, updated_at, row_version | Index investigation and state by created_at/id. Same states as investigation. |
| case_memberships | case_id FK, user_id FK, role_code FK, granted_at, granted_by FK, revoked_at?, revoked_by FK? | Partial unique active membership per case/user. CASE roles only via scoped FK. Index active memberships by user/case. End the old membership and insert a new row on role change. |

The case policy joins membership, active account, role eligibility and fixed permission mapping. Investigation owners can read their investigation metadata and manage its lifecycle. Assigned members can read parent metadata through their own cases. Neither path discloses unassigned case details or counts. Disablement or eligibility revocation ends affected memberships and invalidates sessions in the same transaction. Membership and authority checks are repeated under locks for sensitive mutations. Maintain at least one eligible Investigator per operable case or fail the proposed membership change. If account disablement would remove the last one, disable immediately and suspend case mutations that require Investigator authority until a controlled, separately audited membership recovery. A global admin has no case read grant.

## Evidence and custody

| Table | Fields and relationships | Keys, checks and access indexes |
| --- | --- | --- |
| evidence | case_id FK, label, created_by FK, created_at, state, row_version, original_object_id?, current_holder_id FK? | PENDING, INCOMPLETE, AVAILABLE, UNAVAILABLE, QUARANTINED, ARCHIVED. Scoped FK to the pinned original for this evidence. AVAILABLE, ARCHIVED and UNAVAILABLE require an original and holder. Prepublication states have neither. QUARANTINED may be prepublication or postpublication. Index case/state/created_at/id and case/created_at/id. |
| acquisition_facts | evidence_id FK, actor_id FK, auth_session_id FK, filename, declared_source, method, notes?, declared_sha256?, declared_size_bytes, accepted_at | PK attempt ID. Immutable from reservation. Check size 0–268435456 and bounded text. A retry creates a fresh facts row. |
| acquisition_workflows | attempt_id PK/FK, evidence_id via composite attempt FK, state, reserved_bucket, reserved_key, multipart_id?, lease_until?, expires_at, fence, updated_at, finished_at?, failure_code?, review_deadline?, custody_accepted_by FK?, custody_accepted_at? | Unique reserved bucket/key. Partial unique active attempt per evidence for CREATED, STREAMING or VERIFYING. Index active expiry/lease. Other states COMPLETE, EXPIRED, INTERRUPTED, FAILED_PERSISTENCE and MISMATCH. |
| acquisition_stream_facts | attempt_id PK/FK, streamed_sha256, streamed_size_bytes, finished_at | Insert once before multipart completion. Verify length against declared size before insertion. A declared source digest is a separate claim. A disagreement blocks publication and enters MISMATCH even if stored bytes match the streamed bytes. |
| evidence_objects | evidence_id FK, attempt_id composite FK, storage_namespace, bucket, object_key, version_id, expected_sha256, expected_size_bytes, pinned_at | One pinned original version per attempt, including suspect objects. Unique namespace/bucket/key/version. Composite scoped FK binds it to the attempt’s evidence and immutable stream digest and size. Reject empty version identifiers. Digest is the expectation pending read-back, not an assertion of verified storage. |
| evidence_publications | evidence_id PK/FK, object_id unique scoped FK, verification_check_id unique scoped FK, accepted_by FK, published_at | Insert once after MATCH and custody assignment. The evidence projection points only to this original. Pin, publication, history and expected hashes are never rewritten. |
| original_restore_locations | object_id FK, namespace, bucket, object_key, version_id, verified_at, approved_by FK, recovery_manifest_ref | Append-only physical location mappings with unique storage tuple. Activate a verified mapping through an audited recovery transaction. Keep the historical reference and expected digest. |
| integrity_checks | object_id FK, case/evidence scoped FKs, requested_by FK?, purpose, state, outcome?, observed_size?, observed_sha256?, finished_at?, created_at | Purpose ACQUISITION, ON_DEMAND, DOWNLOAD, ANALYSIS, QUARANTINE_RELEASE or RESTORE. State QUEUED, RUNNING, RETRY_WAIT, COMPLETE, FAILED or CANCELLED. COMPLETE requires outcome MATCH, MISMATCH or UNAVAILABLE. MATCH and MISMATCH require a completed measurement. A successful measurement compares digest and size. An oversized read may fail and restrict access without fabricating a complete digest. Index object/time/id. Persist terminal rows read-only. |
| evidence_incidents | evidence_id FK, check_id scoped FK?, kind, opened_at, resolved_at? | UNAVAILABLE, MISMATCH or SAFETY. Partial unique open incident per evidence. Record subsequent observations in checks/audit. A mismatch takes precedence over unavailable until resolved. |
| quarantine_reviews | incident_id FK, reviewer_id FK, reason, submitted_at, approver_id FK?, approved_at?, release_check_id scoped FK?, decided_at? | Unique review per approval attempt, with at most one undecided review per incident. Expire stale reviews under the incident lock so a new review can be submitted. Distinct reviewer and approver. Release requires a fresh MATCH, an originally published object, and current authority for both users. Failed or stale approvals leave the incident open. |
| custody_transfers | evidence_id FK, from_user_id FK, to_user_id FK, proposed_by FK, recovery_approved_by FK?, recovery_approved_at?, state, proposed_at, expires_at, decided_at?, reason | Distinct users. PROPOSED, ACCEPTED, DECLINED, CANCELLED or EXPIRED. Partial unique PROPOSED per evidence. Index proposed expirations. |
| custody_events | EVENT fields below, evidence_id FK, transfer_id scoped FK?, from_user_id FK?, to_user_id FK? | Append-only, scoped to the evidence’s custody stream. One initial handoff per evidence and one acceptance event per transfer. |

Lock the acquiring user before reserving a slot and count only unexpired CREATED or STREAMING reservations. The upload command claims the attempt under its current fence. Check the reserving session during upload and suppress automatic publication if the actor loses case authority. Recheck the accepting Custodian for reviewed completions. Keep actor and active membership or grant records stable through authorization-sensitive writes. Use one lock order: relevant user IDs in sorted order, investigation, case, evidence, subordinate rows, then ledger heads. Sweeper scans must acquire locks in that order before changing domain state.

A normal publication shares a transaction with the initial holder assignment, acquisition completion, audit and custody appends. Accept transfers under the case and evidence locks, checking the current holder, recipient eligibility, any revocation, and expiry. Expire or cancel proposals after availability loss or a participant loses authority. Holder history survives revoked membership. An audited recovery handoff may be proposed by an assigned Custodian only when the recorded holder no longer has eligible access. An assigned Auditor must approve its reason and a distinct eligible recipient must accept. Recovery appends the actual actors and prior holder and never rewrites history.

Index published digest searches by case, expected hash and size using an immutable publication lookup or a maintained projection. Return candidate IDs only for readable, currently AVAILABLE or ARCHIVED evidence in the same case. Exact digest and size equality is an informational match. Every file retains a distinct evidence row, attempt, original storage reference and custody stream.

## Analysis, reports and dispatch

| Table | Fields and relationships | Keys, checks and access indexes |
| --- | --- | --- |
| forensic_jobs | case/evidence/object scoped FKs, requested_by FK, profile_code, profile_version, config_digest, state, created_at, finished_at?, failure_code? | QUEUED, RUNNING, RETRY_WAIT, SUCCEEDED, UNSUPPORTED, FAILED or CANCELLED. Partial unique case/object/profile/version/config while active. Index evidence/created_at/id. |
| task_runs | forensic_job_id FK?, integrity_check_id FK?, state, available_at, lease_until?, fence, attempt_count, dispatch_generation | Exactly one target FK. Partial unique per non-null target. Durable execution projection with index on state/available_at and expired leases. |
| task_attempts | task_run_id FK, attempt_no, fence, worker_code, started_at, finished_at?, outcome?, tool_version? | Unique run/attempt number and run/fence. Terminal attempt metadata is immutable. |
| findings | job_id FK, attempt_id scoped FK, result_no, kind, schema_version, sanitized_payload, recorded_at | Unique job/result number. Validate kind-specific bounded output before insert. |
| derived_artifacts | job_id FK, attempt_id scoped FK, artifact_no, namespace, bucket, key, version_id, sha256, size_bytes, media_type, created_at | Unique job/artifact number and unique storage tuple. Parent object and config are derived from the immutable job identity. Publish only from its successful fenced attempt. |
| reports | case_id FK, author_id FK, title, created_at, row_version | Index case/created_at/id. |
| report_drafts | report_id PK/FK, narrative, limitations, edited_by FK, updated_at | Version precondition uses reports.row_version. Allow draft and publication only in an OPEN case. |
| report_versions | report_id FK, version_no, published_by FK, published_at, schema_version, canonical_snapshot_bytes, snapshot_sha256 | Unique report/version. Append-only snapshot deliberately captures approved display fields, evidence digest and status, check IDs, findings and provenance as of publication. |
| report_version_evidence | report_version_id FK, evidence_id FK, case_id FK | PK version/evidence. Composite references enforce same case. Keeps evidence provenance queryable apart from the frozen display snapshot. |
| retention_policies | code, revision, description, review_interval_days | Unique code/revision. Positive interval. Versioned system configuration, no disposition command in MVP. |
| case_retention | case_id PK/FK, policy_id FK, review_at, updated_by FK, updated_at, row_version, reason | Index review date. Reassign an explicit policy revision with audit. |
| case_holds | case_id FK, set_by FK, set_at, reason, released_by FK?, released_at?, release_reason? | Consistent release triplet and monotonic time. Allow multiple independent holds. Partial case index for active holds. |
| archive_reviews | case_id FK, incident_id scoped FK, case_version, auditor_id FK, approved_at, review_reason | Unique case/incident/version/auditor. Approval binds the exact open incident and case version being reviewed. The finalizing Custodian must differ from the approving Auditor. Check active permissions and current incident set under locks at archival. |
| outbox | task_run_id FK, generation, created_at, available_at, lease_until?, lease_token?, published_at?, publish_attempts | Unique run/generation. Due index on available_at/id for unpublished rows. Redis message carries run ID and generation. |
| idempotency_records | actor_id FK, scope_kind, scope_id, operation, key, request_sha256, resource_id, http_status, response_projection?, created_at, expires_at | Composite PK actor/scope/operation/key. Scope ID is required even for global commands, which use the deployment UUID. Persist only non-secret creation receipts. Expiry index. |

Domain state, run row, outbox and audit append share a transaction. Relay claims due rows with SKIP LOCKED, commits the lease, publishes outside the transaction, and marks the acknowledged generation only if it still owns the lease. The sweeper can rearm an overdue task with a new generation atomically. Claims compare generation, state and lease and increment the fence. A worker may publish findings, artifacts or verification results only with the currently valid fence and policy. Cancellation invalidates it. Expired claims consume an attempt and follow the bounded retry schedule in the architecture. Reconcile finished-but-unpublished stages before cleanup. For scheduled integrity checks, use the same protocol. Download verification executes inline with no broker dependency and publishes a terminal observation before bytes are sent.

## Ledgers and grants

| Table | Fields and relationships | Keys, checks and access indexes |
| --- | --- | --- |
| ledger_streams | kind, case_id FK?, evidence_id scoped FK?, deployment_id, last_sequence, last_digest | One SYSTEM per deployment, one CASE per case and one CUSTODY per evidence. CHECK target shape by kind. Counters begin at zero with zero digest. |
| audit_events | EVENT fields, scope case FK?, evidence_id scoped FK? | Dedicated SYSTEM or CASE stream. Index authorized case/sequence and actor/time for restricted review. |
| audit_checkpoints | deployment_id, external_ref, manifest_digest, key_id, issued_at, signature | Append-only locally indexed receipt. Unique external_ref and manifest digest. Trusted bytes and keys are read from independent storage. |
| checkpoint_heads | checkpoint_id FK, stream_id FK, sequence, head_digest | Composite PK checkpoint/stream. Each manifest binds its stream inventory and count. |

EVENT columns are UUID id, stream_id FK, sequence bigint, event_type, schema_version, occurred_at, correlation_id, actor_user_id FK?, actor_service_code?, previous_digest, digest and canonical_bytes. Require exactly one actor representation and positive sequence. Unique stream/sequence. The stream selects exactly one event table. Append uses an allowlisted event schema and a domain separator tied to stream kind. The canonical envelope includes deployment and stream UUIDs, event UUID, sequence as a decimal string, previous hash in hex, event code, schema version, actor, UTC fixed-microsecond timestamp, scope, correlation ID and the approved payload. Reject duplicate keys and floating-point values. Compute SHA-256 over RFC 8785 UTF-8 bytes. Persist those bytes, verify their correspondence to indexed fields and recompute on read. Genesis previous digest is 32 zero bytes. Lock heads in deterministic stream ID order after domain locks. Advance sequence and append atomically without PostgreSQL sequences that can create rollback gaps.

Separate owner and migrator from runtime SQL roles. Grant API and worker only role-specific view/command access to sensitive tables. Append routines own ledger/event writes and lock their heads. Privileged routines use fixed search paths, qualified names, no dynamic SQL and revoked PUBLIC EXECUTE. Restrict direct UPDATE, DELETE, TRUNCATE and DDL on immutable facts, published snapshots and ledgers. Add trigger guards for immutable columns and allowed transitions as defense in depth. The API remains the user-scoped enforcement boundary in the MVP. Do not treat pooled connection variables as authentication. Relay can lease and acknowledge only outbox rows. Backup, checkpoint reader and recovery operator each have separate credentials. See external anchoring limits in [Security](SECURITY.md).

Keep a transactionally consistent projection of evidence availability. If a check finds a mismatch after UNAVAILABLE, replace the incident or record escalation to QUARANTINED. An unavailable read while quarantined never clears quarantine. A matching read after UNAVAILABLE uses the current case disposition.

Case archive retains original references, jobs, events, reports, holds and published derived versions. Under case lock ensure CLOSED, re-evaluate current unresolved incidents and approvals, then archive available evidence and preserve unavailable or quarantined states. No cascade or retention-driven data deletion. Timed cleanup applies only to expiring authentication/idempotency records, multipart remnants and reconciled unreferenced derived stages, subject to applicable holds and investigation of orphaned data.

## Entity relationships

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : opens
  USERS ||--o{ USER_ROLE_ELIGIBILITIES : receives
  ROLES ||--o{ USER_ROLE_ELIGIBILITIES : qualifies
  ROLES ||--o{ ROLE_PERMISSIONS : maps
  PERMISSIONS ||--o{ ROLE_PERMISSIONS : enables
  USERS ||--o{ INVESTIGATIONS : owns
  INVESTIGATIONS ||--o{ CASES : contains
  USERS ||--o{ CASE_MEMBERSHIPS : joins
  CASES ||--o{ CASE_MEMBERSHIPS : authorizes
  CASES ||--o{ EVIDENCE : contains
  EVIDENCE ||--o{ ACQUISITION_FACTS : receives
  ACQUISITION_FACTS ||--|| ACQUISITION_WORKFLOWS : tracks
  ACQUISITION_FACTS ||--o| ACQUISITION_STREAM_FACTS : measures
  ACQUISITION_FACTS ||--o| EVIDENCE_OBJECTS : pins
  EVIDENCE ||--o| EVIDENCE_PUBLICATIONS : publishes
  EVIDENCE_OBJECTS ||--o{ INTEGRITY_CHECKS : verifies
  EVIDENCE_OBJECTS ||--o{ FORENSIC_JOBS : inputs
  FORENSIC_JOBS ||--o{ FINDINGS : yields
  FORENSIC_JOBS ||--o{ DERIVED_ARTIFACTS : yields
  FORENSIC_JOBS o|--|| TASK_RUNS : schedules
  INTEGRITY_CHECKS o|--o| TASK_RUNS : schedules
  TASK_RUNS ||--o{ OUTBOX : dispatches
  EVIDENCE ||--o{ CUSTODY_TRANSFERS : transfers
  EVIDENCE ||--o{ CUSTODY_EVENTS : records
  LEDGER_STREAMS ||--o{ CUSTODY_EVENTS : orders
  LEDGER_STREAMS ||--o{ AUDIT_EVENTS : orders
  AUDIT_CHECKPOINTS ||--o{ CHECKPOINT_HEADS : anchors
  LEDGER_STREAMS ||--o{ CHECKPOINT_HEADS : checkpoints
  CASES ||--o{ REPORTS : reports
  REPORTS ||--o{ REPORT_VERSIONS : publishes
  CASES ||--o{ CASE_HOLDS : protects
  CASES ||--o| CASE_RETENTION : schedules
  RETENTION_POLICIES ||--o{ CASE_RETENTION : applies
```

The task run has exactly one target across its two optional relationship types. Auxiliary approval, restore, snapshot membership, attempt and token entities are detailed in the tables.

## Migration and verification plan

Batch 6A implements revision `0001_foundation` on PostgreSQL 17. It creates the 11 identity and case tables above and seeds the five role definitions. The runtime role can read the revision marker. Revision `0002_authentication` installs the fixed permission catalog and grants the API role read and narrowly scoped write access for the authentication flows. Case authorization evaluates active user status, eligibility, permission bindings and case membership. Use the development database owner to run migrations. [Local setup](../apps/api/README.md)

Batch 6C revision `0003_preservation` adds evidence, immutable acquisition and measured-stream facts, pinned objects, initial publication and custody, incidents, original-read observations, idempotency receipts and a dedicated acquisition-verification outbox. Batch 6D adds `0004_operations` for scoped ledger streams, review workflows, operational jobs, reports and retention, and `0005_processing_outputs` for immutable findings and derived artifact references. The operational job table carries lease and dispatch state for integrity work. Import events for preexisting original publications preserve the source publication time and distinguish it from the later ledger event time.

1. Establish schemas, owner and service grants, UUID and digest conventions. Install role/permission catalogs separately from test users.
2. Add identity and scoped investigations, cases and memberships. Add sessions and token constraints. Test revocation, scope and direct database grants first.
3. Add acquisition facts, workflows, evidence objects, observations and publications. Apply deferred circular relationships only after both tables exist. Add ledgers and transition routines before opening writes.
4. Add custody workflows, forensic runs and outbox, then reporting and retention. Create indexes in the same revisions for empty databases. Use separate concurrent-index revisions for populated databases when required.
5. Seed isolated dev/test databases explicitly with synthetic users in all five roles, two unrelated cases, two custodians on one case, revocable sessions, staged attempts and independent sample hashes. Never seed credentials or evidence in production migrations.
6. Validate fresh upgrades, downgrades on disposable databases and repeat upgrades. Test forbidden grants, FK scope, all state edges, rollback without sequence gaps, simultaneous custody acceptance, revoked/pending authority, stale fences and duplicate delivery. Verify canonical bytes with independent implementations and signed fixtures. Fault-inject storage and broker outages on synthetic data. Preserve data through forward repairs in live environments.
