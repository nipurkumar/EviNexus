# Local deployment validation

## Environment

EviNexus was validated in an isolated Windows WSL2
Ubuntu environment using Docker Desktop and synthetic
evidence.

## Verified capabilities

| Validation | Result |
|---|---|
| Backend and frontend container builds | Passed |
| PostgreSQL and Redis startup | Passed |
| Local MinIO source build | Passed |
| Database migrations | Passed |
| Storage policy initialization | Passed |
| Ten-container application startup | Passed |
| Live authentication | Passed |
| Investigation and case creation | Passed |
| Evidence acquisition | Passed |
| Independent integrity verification | Passed |
| Custody transfer | Passed |
| Forensic metadata analysis | Passed |
| Derived artifact generation | Passed |
| Report publication | Passed |
| Audit visibility | Passed |
| Combined stack restart | Passed |
| Synthetic data recovery | Core checks passed |

## Validation boundaries

The demonstrated workflows used synthetic evidence
in an isolated local environment.

Comprehensive automated live acceptance, production
transport security and independent forensic validation
remain incomplete.

The locally built object-storage image is not approved
for redistribution.

See [Recovery validation](RECOVERY_VALIDATION.md)
and [Release readiness](RELEASE_READINESS.md).
