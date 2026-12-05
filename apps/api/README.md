# EviNexus API

Batch 6A provides FastAPI liveness and readiness routes, PostgreSQL connectivity, the initial Alembic revision and Celery broker configuration. The [REST design contract](../../docs/API.md) describes subsequent routes.

## Local setup

Use Python 3.12 or 3.13 and `uv`. Follow the [development infrastructure guide](../../infrastructure/README.md) to configure local services and credentials. From `apps/api`, install the pinned development environment and run the fast checks.

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest -q
```

Supply `EVINEXUS_ENVIRONMENT=development` and `EVINEXUS_MIGRATION_DATABASE_URL` to Alembic in a separate shell or task environment. The migration identity owns the local database. Use the `evi_runtime` identity in `EVINEXUS_DATABASE_URL` for the API. The runtime identity can read only the migration revision in the foundation schema.

```sh
uv run --locked alembic upgrade head
uv run --locked alembic check
```

Load the API settings from your private environment, then run it on loopback. The API runner disables Uvicorn's raw access log and emits structured request events with server-issued correlation IDs.

```sh
uv run --locked python -m evinexus
curl --fail http://127.0.0.1:8000/api/v1/health/live
curl --fail http://127.0.0.1:8000/api/v1/health/ready
```

Configure the ingress to restrict the readiness route and the runtime OpenAPI document to operators in a deployment. Production API settings require verified PostgreSQL, Redis and MinIO TLS connections. Use separately provisioned runtime credentials.

## Integration checks

Supply both database URLs and the service settings for a disposable environment. Integration tests require `EVINEXUS_ENVIRONMENT=test` and loopback services. SQL tests roll back synthetic writes. A disposable MinIO bootstrap identity must have permission to create and delete temporary buckets for the storage test. Use it for that test process only.

```sh
EVINEXUS_RUN_INTEGRATION=1 uv run --locked pytest -q
EVINEXUS_RUN_INTEGRATION=1 EVINEXUS_RUN_STORAGE_TEST=1 uv run --locked pytest -q
```

## Authentication setup

Run the API behind an HTTPS same-origin endpoint. Set `EVINEXUS_AUTH_ORIGIN` to the exact browser origin and set `EVINEXUS_AUTH_KEY` to a private, randomly generated 32-byte key encoded as lowercase hexadecimal. Share the key across API instances. Rotating it invalidates existing sessions. The browser cookie always carries Secure, including in local development.

After upgrading the schema, use a private interactive terminal and the migration owner environment to create the first administrator.

```sh
uv run --locked python -m evinexus.bootstrap_admin
```

The command prompts for credentials and refuses to create a second administrator. The Batch 6D account administration workflow will provide managed account creation and eligibility changes.

The rate limiter uses the ASGI peer address plus an account or token key. When using a reverse proxy, configure trusted forwarding at the ASGI server and restrict backend access to the proxy. The built-in loopback runner ignores forwarded headers. Use a separate disposable Compose project for authentication integration tests because the API opens independent connections and the fixtures commit synthetic accounts. The integration suite uses a separate rate-limit namespace per test.

## Evidence preservation

After applying revision `0003_preservation`, provision private originals and derived buckets with versioning enabled. Give the API identity the bucket-versioning and approved original-prefix PutObject and GetObjectVersion permissions it needs. Give the preservation worker separate credentials for the same originals bucket with narrowly scoped Stat/GetObject and GetObjectVersion access. Keep version-deletion and bucket administration permissions with storage operators. Configure an abort-incomplete-multipart lifecycle policy. Preserve completed versions, including objects retained after failed or ambiguous acquisition.

Run the relay and the preservation worker as separate processes using their private service environments.

```sh
uv run --locked python -m evinexus.preservation_worker relay
uv run --locked python -m evinexus.preservation_worker worker
```

The relay re-emits due verification work until the worker records a durable outcome. The worker reads pinned bytes and uses a leased fence to commit a verified result. Stalled reservations and interrupted streams are reconciled by the relay. The API stages bytes in private temporary files with at most two 256 MiB transfers per process. Use a quota-managed private temporary volume sized for the number of API processes, enforce body and request time limits at ingress, and prevent public storage access.

Start a real preservation worker before running the opt-in storage integration tests. Use isolated PostgreSQL, Redis and MinIO services, and provision the two private versioned buckets. The suite uses synthetic objects and includes a test that removes a pinned synthetic version.

```sh
EVINEXUS_RUN_INTEGRATION=1 EVINEXUS_RUN_STORAGE_TEST=1 uv run --locked pytest -q
```

## Custody, audit and checkpoints

Batch 6D adds custody decisions, scoped audit streams, on-demand original verification, immutable report snapshots, and retention and account controls. The API and verification worker append events through restricted database functions. An external operator reads a consistent inventory of ledger heads and independently signs the exported canonical bytes with a trusted Ed25519 key.

Use a separate database identity with read access to ledger streams and events. For importing checkpoint receipts only, grant it INSERT on the two checkpoint tables. Configure its DSN as `EVINEXUS_CHECKPOINT_DATABASE_URL` with verified TLS for production.

```sh
uv run --locked python -m evinexus.checkpoints export checkpoint.json
# In the independent signing environment, sign those exact bytes with the approved key.
openssl pkeyutl -sign -rawin -inkey trusted-private.pem -in checkpoint.json -out checkpoint.sig
# Publish both files to protected independent storage before importing the receipt.
uv run --locked python -m evinexus.checkpoints import checkpoint.json checkpoint.sig trusted-public.pem signing-key-id storage:checkpoint-reference
```

The signed manifest covers the deployment and the stream heads at export. Import verifies the signature using the independently supplied public key and verifies each signed prefix against the database. A subsequent local write can extend a stream past its checkpoint. Protect the private key and the authoritative manifest outside the API and database trust domain. An operator with full control of those trust domains can defeat local tamper detection.

The preservation worker processes acquisition and integrity checks. Metadata analysis requests can be queued and cancelled. The forensic worker consumes supported analysis jobs and produces findings and derived artifacts. Published artifact reads already enforce case authorization and verify the exact stored version.
