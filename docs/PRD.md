# Product requirements

## Problem and objectives

Investigative teams need to preserve submitted files, establish who controlled them, detect changes to stored bytes, and reproduce how findings were produced. EviNexus gives a small organization a shared case workspace with independently verifiable hashes and custody records. A matching hash establishes byte equality against the recorded digest. Source claims and forensic conclusions still require human evaluation.

## Users

| Role | Responsibility |
| --- | --- |
| Administrator | Manage accounts, system roles and service configuration. Monitor operations using redacted metrics. |
| Investigator | Manage investigations, assigned cases and participants. Document findings, publish reports and close cases. |
| Forensic Analyst | Run supported analyses, interpret results and document methods and limitations. |
| Evidence Custodian | Acquire and verify evidence, handle quarantine review, coordinate custody and administer case retention. |
| Auditor | Inspect assigned case histories, verify evidence and ledger history, and review published reports. |

## MVP requirements

| ID | Requirement |
| --- | --- |
| FR-01 | Provision accounts, authenticate with server-managed sessions, and enforce the case permission matrix for every protected operation. Provide a simple public overview and an authenticated case dashboard. |
| FR-02 | Create investigations and group cases under them. Manage explicit memberships and show eligible cases in the dashboard and vault. |
| FR-03 | Accept individual files with declared source, acquisition method and operator notes. Stream SHA-256, preserve originals, validate stored bytes and expose distinct failure states. Support controlled downloads and asynchronous reverification. |
| FR-04 | Record initial custody, two-party handoffs, verification, archival and significant access. Allow verification of append-only custody and audit chains against trusted checkpoints. |
| FR-05 | Run bounded file-signature and MIME checks, supported image EXIF and PDF metadata extraction, and same-case duplicate detection using verified digests. Record unsupported types and failed jobs explicitly. Preserve provenance for derived artifacts. |
| FR-06 | Build versioned case reports with evidence digests, analysis provenance, limitations and integrity status as of publication. Export a sanitized report without attached original bytes. |
| FR-07 | Support quarantined records, read-only archives, case holds, retention review and operational recovery. Preserve bytes throughout the MVP. |

## Non-functional targets

Use a single-organization deployment with synthetic fixtures. Start with a 256 MiB file limit, two active uploads per user, a 30-minute upload deadline and bounded per-stream buffers. Benchmark a 20-user synthetic workload with 10,000 evidence records. Target p95 under 500 ms for case and evidence list APIs excluding upload, download and background processing. Target WCAG 2.2 AA on core flows and verify keyboard access. Adopt the recovery objectives in the security design and report measured results with the test configuration. [Security](SECURITY.md) · [Roadmap](ROADMAP.md)

## Future scope and exclusions

Future candidates include resumable upload, additional document formats, SSO/MFA, cross-organization deployments, and approved disposition with separate authorization. Defer disk imaging, live memory acquisition, mobile-device extraction, malware execution, archive extraction, OCR, live collection agents and specialized forensic hardware integrations. Exclude active-content execution, offensive exploitation, blockchain and claims of legal admissibility or certification from the MVP.

The permission matrix and lifecycle rules govern feature behavior. [Security](SECURITY.md) · [Architecture](ARCHITECTURE.md)
