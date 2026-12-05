# EviNexus forensic metadata engine

## Verification and publication

`FILE_METADATA_V1` is a metadata-only analysis profile. An authenticated, case-assigned Analyst requests a job. PostgreSQL stores the profile configuration digest with the pinned source attempt. The relay sends only the job UUID. The worker checks the job, current case state, published original, evidence availability and requester authority before reading storage. It checks those conditions again under a database fence before applying any result.

The supervisor reads the exact MinIO object version in 1 MiB chunks, counts the bytes and computes SHA-256. It independently hashes the staged file from the beginning and compares both reads with the published size and digest. A confirmed mismatch quarantines the original, records an incident and stops before parsing. A transient read or artifact-write failure enters retry wait. The worker makes at most four attempts, with delays of approximately 5, 30 and 120 seconds plus jitter. An expired 145-second claim can be replaced. Duplicate deliveries, cancelled jobs and stale fences cannot publish a second result. Deterministic rejects, unsupported formats and confirmed mismatches reach explicit terminal states.

Successful output consists of bounded findings and one canonical JSON artifact. Its provenance includes the evidence, source attempt, job, verified input SHA-256 and size, configuration and its digest, parser versions, warnings and processing time. The artifact is stored under a generated key in the derived bucket. PostgreSQL records its exact MinIO version and its own SHA-256. A single fenced database transaction publishes the findings and artifact reference, advances the job to `SUCCEEDED`, and appends an audit event. A lost fence after a storage write can leave an unreferenced private derived version. Reconcile such versions before any operator cleanup. Original objects are never written by the analysis worker.

Exact SHA-256 and byte-size matches are scoped to available or archived published evidence in the same case. Matches are observations. They preserve distinct acquisition, provenance and custody records.

## Supported signatures and metadata

| Supported input | Signature and metadata |
| --- | --- |
| JPEG | JPEG start marker followed by a Pillow JPEG identification. Width, height, pixel mode and selected EXIF camera, orientation and date/time fields. |
| PNG | PNG signature followed by a Pillow PNG identification. Dimensions, pixel mode and selected EXIF fields when present. |
| PDF | A PDF header and strict pypdf parsing. The document information dictionary supplies selected bibliographic and date fields. Encrypted PDFs are unsupported. |
| DOCX, XLSX, PPTX | A ZIP signature, one supported OOXML override with its matching main member, and optional core properties. The parser reads only the type inventory and core properties. |

Filename extensions and client-declared MIME types are compared with the signature result. The browser supplies its file type when it has one. Other clients can submit `declared_mime_type` with the acquisition facts. Generic octet-stream or absent labels do not imply a mismatch. A label mismatch alone is an observation and does not indicate maliciousness. Signature recognition and selected metadata do not validate all content in a file. Dates and author fields are source assertions. Embedded links, active content, scripts, macros, attachments and page content are outside the metadata profile. Macro-bearing Office packages, legacy Office formats, arbitrary archives and unknown signatures are unsupported.

Office processing never extracts files. It rejects path and symlink entries, encrypted members, duplicate names, unsupported compression, high expansion ratios and excessive member counts or declared expanded size. XML processing rejects DTDs, entities and external references. The profile allows a 64 MiB parser input, a 128 KiB result, 24 million image pixels, 1,024 ZIP members and 256 KiB per XML part, with a 128 MiB aggregate ZIP expansion allowance. Metadata values are limited to 300 characters. GPS and serial metadata, image pixel analysis, page rendering, archive recursion, deleted-file recovery, live memory and malware execution are excluded.

## Isolation and operation

The Linux parser receives a read-only file descriptor and a private output descriptor. The supervisor launches it with an empty environment and no broker, database or object-store credentials. After trusted imports, the parser installs a seccomp syscall allowlist. It permits bounded computation and input/output on the inherited descriptors. It denies filesystem opens, sockets and new processes. It fails closed if it cannot install the filter. Parser limits include 384 MiB of address space, 20 seconds of CPU and a 30-second supervisor wall timeout. Celery analysis has a 120-second hard limit. The child also receives a termination signal if the supervisor process dies.

The forensic Compose overlay runs the supervisor as a non-root user with dropped capabilities, a read-only root, quota-limited temporary storage, and memory, CPU and process limits. It attaches only to internal control and storage networks. PostgreSQL and Redis share the control network. MinIO is on the storage network. The relay attaches only to the control network. This configuration is a defense against direct egress. Production firewall rules and runtime policy still require deployment validation.

1. Run migration `0006_forensic_engine`, then apply `infrastructure/postgres/forensics.sql` as the database operator. Create separate login roles for the worker and relay and grant the corresponding group memberships. The worker cannot read password hashes or sessions. The relay can read analysis scheduling columns and move delivery deadlines.
2. Create distinct MinIO credentials with the original-version-read and derived-write policies in `infrastructure/minio/`. Replace the sample bucket names with the configured buckets and enable versioning on both. Keep these credentials separate from the API and preservation worker. API delivery still verifies pinned derived bytes at download.
3. Provide separate worker and relay environments. Use `EVINEXUS_FORENSIC_DATABASE_URL` for the worker, `EVINEXUS_FORENSIC_RELAY_DATABASE_URL` for the relay and `EVINEXUS_FORENSIC_REDIS_URL` for the broker. The worker also needs `EVINEXUS_FORENSIC_ORIGINAL_ACCESS_KEY`, `EVINEXUS_FORENSIC_ORIGINAL_SECRET_KEY`, `EVINEXUS_FORENSIC_ARTIFACT_ACCESS_KEY` and `EVINEXUS_FORENSIC_ARTIFACT_SECRET_KEY`. `EVINEXUS_FORENSIC_MINIO_ENDPOINT` is the worker's reachable MinIO endpoint. If the worker reaches MinIO through a different DNS name, set `EVINEXUS_FORENSIC_STORAGE_NAMESPACE` to the original namespace recorded by the API. Production requires verified PostgreSQL, Redis and MinIO TLS.
4. Run the existing preservation services and start the forensic worker and relay. For the Compose overlay, point `EVINEXUS_FORENSIC_WORKER_ENV_FILE` and `EVINEXUS_FORENSIC_RELAY_ENV_FILE` to private environment files. In development, the minimal supervisor commands are below.

```sh
uv run --locked python -m evinexus.forensic_worker worker
uv run --locked python -m evinexus.forensic_worker relay
```

The container image can be built from `apps/api/forensic.Dockerfile`. If the approved build network uses a private CA, pass its trust bundle through the optional BuildKit secret `build_ca`. The bundle is used during install and is not copied into the image.

The sandbox shares the host kernel, and the worker supervisor is trusted with restricted service credentials. Production service identity management, the network boundary and independent adversarial review are deployment validation work. An interrupted supervisor can leave an isolated staging directory on a non-ephemeral host. Configure a dedicated quota-managed temporary filesystem and remove abandoned staging only after the owner process and its lease have expired.

## Phase 13 synthetic validation

The worker integration reran with separately scoped PostgreSQL, MinIO reader and MinIO writer credentials. Two synthetic acquisitions with identical bytes had distinct custody streams and event digests. After analysis, the authorized original download matched the input bytes. The derived payload matched its recorded SHA-256 and referenced the verified source. A synthetic integrity mismatch quarantined the record and published no artifact. Duplicate deliveries and stale fences were exercised.

Bounded parser runs covered known-answer hashing, malformed files, Office active-content rejection and benign system-call denial. The local harness ran the workers on the host. Production container enforcement, kernel escape resistance and a coordinated object-store restore remain independently unvalidated.

## Finalization validation scope

The current offline suite covers known-answer hashing, short reads, supported image, PDF and macro-free Office metadata, label observations, unsupported and malformed input and the Linux parser syscall restrictions. GNU `sha256sum` independently confirmed the empty and `abc` digests. A standalone disposable MinIO instance returned the pinned `abc` version unchanged after a later write to the same synthetic key. Database-backed worker, duplicate, custody, derived artifact and mismatch checks remain historical until the services can be rerun together. The component result establishes versioned storage behavior in that test only. No coordinated recovery or independent forensic review was performed. [Test report](TEST_REPORT.md) · [Recovery](RECOVERY_VALIDATION.md)
