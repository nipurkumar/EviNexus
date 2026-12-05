# EviNexus career package

Use the scope and reported results that apply to the audience. The real lifecycle previously ran on isolated local services with synthetic evidence. The final containerized rehearsal remains open. The project establishes neither production adoption nor independent forensic validation.

| Role | One-line description | Two-line summary | ATS keywords |
| --- | --- | --- | --- |
| Cybersecurity Engineer | Built a case-scoped evidence platform with verified preservation and layered defensive controls. | Designed the upload, session and storage trust boundaries. Tested local ingress decisions and abuse budgets against Redis. | threat modeling, least privilege, defense in depth, Docker, Redis |
| Digital Forensics Analyst | Built a synthetic evidence workbench for preservation, custody and bounded forensic metadata. | Reverify pinned originals with SHA-256 and preserve duplicate acquisitions separately. Inspect signatures and extracted metadata as observations. | digital evidence, SHA-256, EXIF, file signatures, provenance |
| SOC Analyst | Built an investigation workspace that connects evidence status, custody and analysis findings. | Triage mismatches separately from availability and unknown integrity. Use case-scoped queues and reports to explain what happened and what remains uncertain. | investigation, evidence triage, audit logging, case management |
| Application Security Engineer | Hardened authorization, session and untrusted-upload boundaries for a forensic web application. | Implemented trusted ingress attribution and atomic auth budgets. Exercised scoped access and secure workflow failure states. | AppSec, RBAC, CSRF, Argon2id, FastAPI, Pytest |
| Security Software Engineer | Built cryptographically verifiable evidence and audit workflows for a modular monolith. | Bound original object versions to hashes and provenance. Separated untrusted parsing and state transitions using restricted workers and durable jobs. | secure software, audit hash chains, Ed25519, Celery, MinIO |
| Backend Developer | Built a FastAPI and PostgreSQL API for transactional evidence workflows. | Modeled immutable records and durable dispatch through SQLAlchemy and Alembic. Verified retry, abort and case scope using synthetic tests. | FastAPI, SQLAlchemy, PostgreSQL, Alembic, REST, Redis |
| Full Stack Developer | Built a typed Next.js and FastAPI workbench for the digital evidence lifecycle. | Connected session-aware workspaces, verified upload status and evidence review. Ran fixture and intercepted-response browser regressions. | Next.js, React, TypeScript, OpenAPI, Playwright, accessibility |
| DevSecOps Engineer | Designed private Compose deployment and test gates for an evidence management platform. | Applied separate service identities, private routing and locked builds. Documented trusted ingress and coordinated recovery gates. | Docker Compose, nginx, GitHub Actions, SBOM, recovery |

## Role-specific accomplishments

**Cybersecurity Engineer**

- Scoped evidence access to case membership and explicit operations, including evidence retrieval and custody changes.
- Enforced gateway socket trust and Redis auth budgets. Tested concurrent requests, independent clients and shared-network handling with synthetic identities.
- Documented worker isolation, TLS and recovery assumptions as release gates.

**Digital Forensics Analyst**

- Recorded acquisition source, actor and pinned storage version with streaming SHA-256 and independent read-back before publication.
- Extracted selected image, PDF and Office metadata through a bounded subprocess. Kept mismatch observations distinct from maliciousness or attribution.
- Linked derived artifacts to original evidence, job and tool metadata. Preserved independent acquisition and custody histories for duplicate candidates.

**SOC Analyst**

- Built an investigation dashboard and evidence vault with case-scoped filters and processing status.
- Presented integrity mismatch, pending and unknown states separately, with recorded verification context.
- Connected custody history, analysis warnings and report views to support evidence review and handovers.

**Application Security Engineer**

- Implemented Argon2id passwords, revocable sessions and origin and CSRF checks for sensitive mutations.
- Replaced implicit forwarding trust with an explicitly pinned gateway peer and conservative fallback behavior.
- Tested permission boundaries on synthetic case data in the earlier service suite and kept fresh fixture and integration results distinct.

**Security Software Engineer**

- Built scope-bound append-only audit records with canonical serialization, predecessor digests and externally signed checkpoint verification.
- Used job fencing and versioned storage references to prevent stale delivery from publishing an inconsistent result.
- Kept upload bytes and active document content outside browser rendering and routed supported metadata through restricted parsing.

**Backend Developer**

- Modeled acquisitions, evidence, memberships, ledger streams and durable dispatch in PostgreSQL with Alembic migrations.
- Reduced SQL statements for a 100-row evidence page from 206 to 7 by batching related metadata after authorization and cursor selection, measured on a local 1,000-record synthetic case.
- Implemented retryable asynchronous workflows and normalized error responses for storage and processing failure.

**Full Stack Developer**

- Integrated typed OpenAPI contracts, session handling and case-aware navigation across Next.js and FastAPI.
- Built evidence tables, custody timeline, upload feedback and responsive technical data presentation.
- Ran 25 Chromium tests on the current frontend, including fixture isolation, reduced motion and narrow evidence details. Several protected browser scenarios intercept API responses.

**DevSecOps Engineer**

- Configured private Compose networks, a loopback nginx gateway, dedicated worker identities and versioned persistence.
- Added Chromium and OpenAPI checks to locked CI workflows. Validated the combined Compose configuration locally.
- Generated a production npm component inventory and documented release gates for exact-image licensing and coordinated restore.

**Stack**
Next.js App Router, React, TypeScript, Tailwind, Radix, TanStack Query, FastAPI, Python, PostgreSQL, SQLAlchemy, Alembic, MinIO, Redis, Celery, nginx, Docker Compose, Pytest, Playwright and GitHub Actions.

## Presentation

- **30 seconds.** EviNexus is an educational digital evidence workbench. It records who collected an original, preserves a pinned version, verifies those bytes and shows what analysis found or could not determine. I focused on case-scoped access and a history reviewers can inspect.
- **One minute.** Start with the 30-second pitch. Explain that PostgreSQL holds workflow and ledger records, MinIO holds versioned bytes, and workers reverify evidence before extracting metadata. Show the difference between unknown integrity and a recorded mismatch on synthetic records.
- **Two minutes.** Add why a case-scoped role matters, what custody tracks, and how a failed preservation check affects availability. Close with the private-demo scope and what a production rollout would still have to validate.
- **Five minutes.** Use the [portfolio demo](PORTFOLIO.md#five-minute-demonstration).
- **Ten minutes.** Spend minutes 0–2 on scope, sign-in and role. At 2–4 create a synthetic investigation and case, assign a participant and acquire a known-answer file. At 4–6 show persisted verification, download and a second acquisition with identical bytes. At 6–8 explain analysis, provenance and a custody transfer. At 8–10 publish a synthetic report, inspect the audit trail and explain the recovery gate. Run these steps live only after rehearsal. When services are unavailable, use labeled fixtures and historical test evidence.
- **Architecture walkthrough.** Follow browser → gateway → API → PostgreSQL and MinIO. Follow the durable job through relay, Redis, Celery and the isolated parser. [Architecture](ARCHITECTURE.md)
- **Security walkthrough.** Explain gateway peer, session and CSRF checks, the case boundary, storage grants and externally held signed checkpoints. [Security](SECURITY.md)
- **Forensic walkthrough.** Explain streaming SHA-256, exact-version read-back, reverified parser input, label observations and artifact provenance. [Forensic engine](FORENSIC_ENGINE.md)

## STAR examples

- **Evidence list.** The authorized evidence page performed repeated metadata queries. I batched the related reads after cursor selection while preserving case scoping. A local 1,000-record fixture reduced a 100-row request from 206 to 7 SQL statements. [Performance](PERFORMANCE.md)
- **Misleading integrity status.** An unverified item and a mismatch need different operator actions. I made each state explicit and exercised the presentation on a narrow screen and in regression tests.
- **Shared login limit.** All clients proxied through one gateway previously shared the same address key. I pinned the trusted peer and verified atomic Redis limits, independent addresses and shared-network behavior locally. Actual external ingress remains a deployment gate. [Release readiness](RELEASE_READINESS.md)

## Public-facing drafts

**GitHub**
EviNexus is an educational digital evidence workbench with case-scoped access, versioned evidence preservation, SHA-256 verification, custody timelines and bounded metadata extraction.

**LinkedIn project description**
I built EviNexus to explore how digital evidence can move from acquisition to verified preservation, analysis and review. It uses a typed Next.js workbench, FastAPI, PostgreSQL, versioned object storage and restricted background workers.

**LinkedIn launch post draft**
I built EviNexus, a portfolio project for digital evidence management and forensic metadata review. The workflows cover acquisition, exact-version SHA-256 verification, custody history and case-scoped analysis. My favorite engineering problem was keeping the preserved original and its custody history distinct from parser output and duplicate observations. The current walkthrough uses labeled synthetic records. Before I would host it for others, I would validate the complete deployment and rehearse a coordinated database and object-store restore.
