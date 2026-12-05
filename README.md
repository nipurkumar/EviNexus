<div align="center">

# EviNexus

### Digital Evidence. Verified Integrity.

**Digital Evidence Management & Forensic Analysis Platform**

![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

![License](https://img.shields.io/badge/License-MIT-blue)
![Browser Tests](https://img.shields.io/badge/Browser%20Tests-49%20Passed-success)
![Manual Checks](https://img.shields.io/badge/Manual%20Checks-73%20Passed-success)
![Demo](https://img.shields.io/badge/Public%20Demo-Live-success)

**[Launch Live Demo](https://evinexus.vercel.app/demo)
[Documentation](docs/README.md)
[Architecture](docs/ARCHITECTURE.md)
[Security](docs/SECURITY.md)**

</div>

![EviNexus production landing page](docs/screenshots/public-demo/demo-landing.png)

## Overview

EviNexus is an educational, portfolio-grade digital
evidence management and forensic metadata platform
designed around evidence preservation, integrity
verification, chain of custody, controlled access
and reproducible forensic reporting.

The platform combines a modern investigation workbench
with a private forensic processing architecture that
preserves original evidence, verifies stored bytes
and records traceable examination results.

EviNexus is not an independently certified forensic
product and makes no claim of legal admissibility.

## Live demonstration

**Demo URL:** https://evinexus.vercel.app/demo

The public sandbox is accessible without installing
software, starting Docker or running the private backend.

### Public demo accounts

| Role | Email |
| --- | --- |
| Administrator | admin@demo.evinexus.app |
| Investigator | investigator@demo.evinexus.app |
| Forensic Analyst | analyst@demo.evinexus.app |
| Evidence Custodian | custodian@demo.evinexus.app |
| Auditor | auditor@demo.evinexus.app |

**Common demo password:** `EviNexusDemo2026!`

These credentials are intentionally public sandbox
selectors. They are not private backend credentials.

The sandbox includes 35 recorded synthetic records
from a local EviNexus examination, including three
investigations, four evidence items, four integrity
checks, eight forensic findings and three published
report versions.

Interactive operations are browser-based simulations.
Newly generated synthetic sample hashes and simulated
report snapshot hashes are computed in the browser.
Recorded integrity results are replayed rather than
independently reverified against original stored bytes.

Changes are temporary. The public sandbox does not
provide real authentication, server-side authorization,
persistent evidence storage or live forensic workers.

Do not submit real, confidential or personal evidence.

## Application screenshots

### Investigation command center

![Public demo dashboard](docs/screenshots/public-demo/demo-dashboard.png)

### Evidence management and integrity verification

| Evidence vault | Integrity verification |
| --- | --- |
| [![Evidence vault](docs/screenshots/public-demo/demo-evidence.png)](docs/screenshots/public-demo/demo-evidence.png) | [![Integrity verification](docs/screenshots/public-demo/demo-integrity.png)](docs/screenshots/public-demo/demo-integrity.png) |

### Forensic examination

![Forensic examination](docs/screenshots/public-demo/demo-forensics.png)

### Reporting and administration

| Forensic reports | Account administration |
| --- | --- |
| [![Reports](docs/screenshots/public-demo/demo-reports.png)](docs/screenshots/public-demo/demo-reports.png) | [![Administration](docs/screenshots/public-demo/demo-administration.png)](docs/screenshots/public-demo/demo-administration.png) |

### Audit interface

![Audit interface](docs/screenshots/public-demo/demo-audit.png)

All screenshots above depict the deployed synthetic
public sandbox, not confidential investigations.

## Core capabilities

| Area | Private engine capability |
| --- | --- |
| Investigation management | Investigations, case memberships, scoped dashboards and evidence vaults |
| Authentication | Argon2id passwords, expiring sessions, activation and reset workflows |
| Authorization | Server-enforced role and case permissions |
| Evidence preservation | Streamed acquisition, SHA-256 hashing and pinned object versions |
| Integrity verification | Independent stored-byte verification and mismatch quarantine |
| Chain of custody | Authorized handoffs and append-only custody events |
| Auditability | Tamper-evident ledger chains and externally signed checkpoints |
| Forensic processing | Isolated signature detection and bounded metadata extraction |
| Duplicate detection | Case-scoped duplicate candidates based on evidence metadata |
| Reporting | Versioned report snapshots and derived artifact provenance |
| Recovery | PostgreSQL and exact-version object-store reconciliation |

Global administration does not automatically grant
access to private investigation cases.

## System architecture

### Public portfolio sandbox

```mermaid
flowchart LR
    U["Recruiter / Visitor"] --> V["Vercel - Next.js"]
    V --> L["Public demo account selector"]
    L --> W["Role-specific workbench"]
    W --> D["Recorded synthetic dataset"]
    W --> S["Browser-based simulations"]
    S --> H["Web Crypto SHA-256"]
```

The public sandbox is isolated from the private
forensic services.

### Private forensic engine

```mermaid
flowchart LR
    Browser --> Gateway["nginx gateway"]
    Gateway --> Web["Next.js workbench"]
    Gateway --> API["FastAPI modules"]
    API --> DB[("PostgreSQL state and ledgers")]
    API --> Store[("Versioned MinIO")]
    Relay["Task relay"] --> DB
    Relay --> Broker["Redis"]
    Broker --> Worker["Preservation and forensic workers"]
    Worker --> DB
    Worker --> Store
    Worker --> Parser["Isolated metadata parser"]
```

The backend uses a modular monolith with transactional
workflow state and separately isolated processing
workers.

### Evidence lifecycle

```mermaid
flowchart TD
    A["Reserve acquisition"] --> B["Stream to staging and hash"]
    B --> C["Write and pin object version"]
    C --> D{"Read back and verify"}
    D -->|Match| E["Publish original and custody event"]
    D -->|Mismatch or failed read| F["Restrict publication and record outcome"]
    E --> G["Authorize and reverify download"]
    E --> H["Reverify and analyze"]
    H --> I["Store derived output with provenance"]
```

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, Radix UI, TanStack Query |
| Backend | Python, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Object storage | MinIO |
| Background processing | Redis, Celery |
| Security | Argon2id, SHA-256, RBAC, case-scoped authorization, signed checkpoints |
| Infrastructure | Docker Compose, nginx, Linux, WSL2 |
| Testing | Pytest, Playwright, ESLint, TypeScript |
| Public hosting | Vercel |

## Supported forensic scope

The private metadata profile supports bounded parsing
of JPEG, PNG, PDF, DOCX, XLSX and PPTX.

Supported observations include file signatures,
declared MIME comparisons, selected image and document
metadata, duplicate candidates and derived artifact
provenance.

The public dataset contains recorded PNG examination
results. Synthetic email and network-log evidence
demonstrate evidence management, not specialized email
or network forensic parsing.

The engine excludes encrypted PDFs, macro-bearing
Office packages, legacy Office formats, arbitrary
archive extraction, malware execution, disk imaging,
live memory acquisition and mobile device extraction.

[Forensic engine documentation](docs/FORENSIC_ENGINE.md)

## Validation and engineering results

| Validation | Result |
| --- | --- |
| Phase 22 manual sandbox checks | 73 passed |
| Phase 22 automated browser regression | 49 passed |
| Production frontend build | Passed |
| ESLint and TypeScript | Passed |
| OpenAPI contract consistency | Passed |
| Private local deployment | Ten containers started |
| Synthetic evidence lifecycle | Demonstrated |
| Coordinated database and object recovery | Four pinned versions reconciled |
| Public sandbox deployment | Verified on Vercel |
| Laptop-independent access | Verified by project owner |

The historical Phase 21 backend run recorded 17
passing tests and 15 service-dependent skips.
These are not represented as a complete current
backend acceptance run.

### Database optimization

A local benchmark using 1,000 synthetic unpublished
records measured the following improvements for a
100-row evidence page:

| Metric | Before | After | Reduction |
| --- | ---: | ---: | ---: |
| SQL statements | 206 | 7 | 96.6% |
| Median request time | 129.00 ms | 12.40 ms | 90.4% |

Measurements were taken in-process over ten requests
per configuration after warm-up. They are not
production throughput or latency guarantees.

[Benchmark methodology](docs/PERFORMANCE.md)

### Recovery validation

The local recovery exercise preserved four pinned
object versions, their version IDs, SHA-256 digests
and byte lengths.

Published report snapshot integrity was independently
verified. Restored authentication sessions were revoked.

The exercise took 23 minutes and 47 seconds.
This is not a complete application-level RTO
measurement or a validated production recovery target.

[Recovery validation](docs/RECOVERY_VALIDATION.md)

## Run locally

### Public sandbox development

Use a compatible Node.js installation and the
committed npm lockfile.

```bash
git clone https://github.com/nipurkumar/EviNexus.git
cd EviNexus/apps/web
npm ci
npm run dev
```

Open `http://localhost:3000/demo`.

### Development fixture

```bash
EVINEXUS_DEV_FIXTURES=1 npm run dev
```

Open `http://localhost:3000/dev-workspace`.

The development fixture is intentionally unavailable
in production.

### Private full-stack environment

Use Linux or Windows with Docker Desktop and WSL2.

Follow the [deployment guide](docs/DEPLOYMENT.md)
for private configuration, image builds, PostgreSQL
migrations, object-store initialization and worker
startup.

Use synthetic evidence and keep deployment credentials,
original evidence, database exports and checkpoints
outside Git.

The exact MinIO source release was built for private
local validation. Its executable and container image
are not distributed by this repository.

### Frontend verification

```bash
cd apps/web
npm ci
npx playwright install chromium
npm run lint
npm run typecheck
npm run contract:check
npm run build
npx playwright test --workers=1
```

## Repository structure

```text
EviNexus/
├── apps/
│   ├── api/           Backend and forensic services
│   └── web/           Next.js investigation workbench
├── infrastructure/    Private deployment configuration
├── docs/              Architecture and validation
├── README.md
├── CHANGELOG.md
└── LICENSE
```

## Security and limitations

A SHA-256 match establishes equality of compared
bytes at verification time. It does not establish
the truth, origin or authenticity of their content.

Ledger events bind canonical envelopes, scope,
sequence and previous digests. Independently retained
signed checkpoints help detect changes to anchored
history, subject to the documented trust boundaries.

The public sandbox is not a security boundary.
Its role restrictions illustrate intended workflows,
not server-enforced access control.

Full production HTTPS and ingress validation,
independent forensic certification, complete restored
application startup and comprehensive live acceptance
remain outside the demonstrated release scope.

[Security architecture](docs/SECURITY.md)

## Documentation

| Document | Purpose |
| --- | --- |
| [Architecture](docs/ARCHITECTURE.md) | System design |
| [Database](docs/DATABASE.md) | Data model |
| [Security](docs/SECURITY.md) | Authorization and trust boundaries |
| [Forensic engine](docs/FORENSIC_ENGINE.md) | Supported examination scope |
| [Deployment](docs/DEPLOYMENT.md) | Private infrastructure setup |
| [Local validation](docs/LOCAL_DEPLOYMENT_VALIDATION.md) | Local deployment evidence |
| [Recovery](docs/RECOVERY_VALIDATION.md) | Recovery exercise |
| [Performance](docs/PERFORMANCE.md) | Benchmark methodology |
| [Test report](docs/TEST_REPORT.md) | Historical testing evidence |
| [Portfolio](docs/PORTFOLIO.md) | Demonstration and interview guide |
| [Release readiness](docs/RELEASE_READINESS.md) | Release boundaries |
| [Roadmap](docs/ROADMAP.md) | Future development |

## Release status

| Release scope | Status |
| --- | --- |
| Public synthetic sandbox | Live |
| Private portfolio walkthrough | Ready |
| Private local forensic engine | Demonstrated workflows validated |
| Production forensic service | Not approved |
| Container image redistribution | Not approved |

## License

EviNexus-authored project code is licensed under
the [MIT License](LICENSE).

Copyright © 2026 Nipur Kumar.

Third-party dependencies, fonts and services retain
their respective licenses. See the
[third-party notices](docs/THIRD_PARTY_NOTICES.md).

## Author

**Nipur Kumar**

[GitHub](https://github.com/nipurkumar)
[LinkedIn](https://[linkedin.com/in/nipur-kumar](https://www.linkedin.com/in/nipur-kumar-44621825a)
[Live Demo](https://evinexus.vercel.app/demo)

---

<div align="center">

**EviNexus — Digital Evidence. Verified Integrity.**

</div>
