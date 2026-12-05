# Roadmap and acceptance gates

| Phase | Acceptance gate |
| --- | --- |
| 0 · Workspace | One root repository, documented boundaries, checked tooling and evidence exclusions. |
| 1 · Specification | Product requirements, permission matrix, six state machines, threat model and architecture decisions agree. Five Mermaid diagrams parse. |
| 2 · Database and API design | Review schema constraints, lifecycle edges, permissions and the OpenAPI contract. Verify document and contract structure. |
| 3 · Foundation | Build from maintained lockfiles. Apply and roll back initial migrations on a disposable database. Test every matrix operation using allowed, cross-case, disabled and revoked identities. Verify redacted logs, session expiry and rotation, CSRF rejection and distinct storage/service credentials. Prove developers can start a local stack using only documented settings. |
| 4 · Evidence lifecycle | A synthetic 256 MiB upload and verified read-back produce matching hashes. Demonstrate bounded memory by keeping incremental API RSS under 64 MiB for one stream. Inject disconnect, store outage, lost multipart response, crash before database commit, missing version and byte mismatch. Require explicit failure state and zero released bytes on failed verification. Concurrent attempts and competing acceptances each yield at most one successful transition. Verify ledger checks detect mutation, reorder and anchored truncation. |
| 5 · Analysis and reporting | Show deterministic metadata results on representative benign fixtures, explicit unsupported and failed states, case-local duplicate matches, and full provenance for every published artifact. Kill a worker and flush a disposable broker. All eligible work must recover after restart without duplicate publication. Verify sandbox egress and file boundaries using benign probes. Publish and export a report with an immutable evidence snapshot and pass role checks. |
| 6 · Release assessment | Meet the documented p95 target and verify keyboard access and WCAG 2.2 AA on core flows. Restore a synthetic backup within four hours from a recovery point no more than 24 hours old. Verify all references and external anchors. Record procedures, actual measurements and residual risks before release approval. |

These are planned gates. Public deployment requires separate approval. [Requirements](PRD.md) · [Architecture](ARCHITECTURE.md) · [Security](SECURITY.md)

The table records engineering acceptance gates. Its numbers organize technical dependencies.  records the actual phase sequence and test outcomes.

## Future release gates

Repeat the full private Compose lifecycle using an approved MinIO image. Verify production ingress and role enforcement, then rehearse coordinated database and versioned object recovery with external checkpoints. Finish physical-device, browser and assistive technology coverage. Measure concurrent synthetic acquisitions and worker behavior before committing to field targets. MIT licensing is owner-approved. A separate instruction is required before publishing or deploying. [Portfolio milestone](PORTFOLIO.md#after-this-milestone)
