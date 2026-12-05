# EviNexus deployment and operations

## Private local stack

Use Docker Engine with Compose 2.24.4 or later and Python 3.12. On Windows, use Docker Desktop with Linux containers and run these commands in WSL2 Bash from a Linux filesystem. On Linux, use Bash and a trusted Docker daemon. Use synthetic data for this setup. The private gateway binds only to `127.0.0.1:8080`. PostgreSQL, Redis, the MinIO console, workers and application services publish no host ports in the application overlay.

```bash
python3 infrastructure/local_config.py .local-deploy
D=(docker compose --env-file .local-deploy/compose.env -p evinexus-local
  -f infrastructure/compose.yaml -f infrastructure/compose.forensics.yaml
  -f infrastructure/compose.app.yaml --profile object-store --profile forensics)
docker build -t evinexus-forensics:local -f apps/api/forensic.Dockerfile apps/api
"${D[@]}" build web
"${D[@]}" up -d --wait postgres redis
"${D[@]}" up -d minio
"${D[@]}" run --rm --no-deps --env-from-file .local-deploy/migration.env \
  --entrypoint alembic api -c /app/alembic.ini upgrade head
"${D[@]}" exec -T postgres psql -U postgres -d evinexus -v ON_ERROR_STOP=1 \
  < infrastructure/postgres/forensics.sql
"${D[@]}" exec -T postgres psql -U postgres -d evinexus -v ON_ERROR_STOP=1 \
  < .local-deploy/forensic-logins.sql
"${D[@]}" run --rm -T --no-deps --env-from-file .local-deploy/storage-init.env \
  --entrypoint python api - < infrastructure/minio/init.py
"${D[@]}" up -d --no-build --wait
curl -fsS http://localhost:8080/api/v1/health/ready
```

Use the PostgreSQL login script once on a fresh deployment. If MinIO is still starting, wait for its startup log before running the storage initializer. It creates private versioned buckets and attaches distinct API, preservation, original-reader and artifact-writer policies. If a registry requires a corporate CA, use Docker BuildKit's `--secret id=build_ca,src=/path/to/trusted-ca-bundle.pem` with each Dockerfile. Keep TLS verification enabled. An approved private MinIO image mirror can be selected in `compose.env` using `EVINEXUS_MINIO_IMAGE`. Pin that image by digest before release. The generated API Origin is `http://localhost:8080`. If changing the port, update both the origin and published port. The local browser depends on Chromium's localhost Secure-cookie support.

Bootstrap the first administrator once from a private terminal with `"${D[@]}" run --rm --no-deps --env-from-file .local-deploy/migration.env --entrypoint python api -m evinexus.bootstrap_admin`. The command prompts privately. The frontend container uses Next.js standalone and the gateway routes same-origin API requests directly to FastAPI. The Python image is shared by the API, preservation commands and forensic workers with different entrypoints and service environments. Workers and relays retain their process limits and isolated parser behavior. Disk-backed API staging requires a quota and recovery procedures before production use. Development preservation uses the same database role as the API, with distinct object-store credentials.

## HTTPS and production gates

Place an approved HTTPS reverse proxy or managed TLS load balancer in front of the private gateway. Redirect HTTP to HTTPS and enforce HSTS after verifying the domain and TLS configuration. Set the single production Origin to the HTTPS hostname. Require verified PostgreSQL TLS, Redis TLS and verified MinIO TLS. Keep the gateway and dependency ports private. Preserve upload streaming, maximum 256 MiB and bounded timeouts at every proxy hop. Restrict diagnostic access and readiness sampling. Validate CSP against the deployed browser runtime and verify trusted client-address forwarding before changing proxy-trust settings. Use deployment-injected service-specific secrets, never public frontend variables. Rotate independently scoped credentials and keep database owner and storage operator secrets out of the app and workers.

CI runs on pushes and pull requests with read-only repository permission and no deployment secrets. It performs frontend lint, type checks, build and npm advisory checks, plus Python lint, offline-capable unit tests and a Python advisory audit. CI also builds both images without publishing them. Live infrastructure and deployment checks remain operator validation. Require CI on protected branches and separate any future publication or deployment credentials behind an approved environment.

## Migrations, persistence and rollback

Take a storage-aware backup and verify the prior external checkpoint. Stop writers and relays for incompatible changes. Run `alembic -c /app/alembic.ini current`, `upgrade head` and schema drift checks with the owner identity. Start the runtime only when readiness reports the expected revision and storage versioning. If an application-only regression occurs, restore the previous compatible image. For incompatible schema changes, prefer a reviewed forward fix or restore into an isolated deployment from a known recovery point. Run downgrade rehearsals on disposable data. Do not apply a downgrade that discards forensic records to live evidence.

Keep versioned MinIO data and PostgreSQL WAL/backups in separately protected storage. Record each pinned original and artifact version with its digest and an externally retained signed ledger manifest. A recovery drill must restore database and object versions together, verify bytes and signed prefixes, revoke restored sessions, and resume tasks only after reconciliation. Redis delivery is recoverable from durable PostgreSQL state. Preserve legal holds in backups. `docker compose down` keeps volumes; `down -v` is suitable only for explicitly disposable stacks. [Recovery and checkpoint requirements](SECURITY.md#retention-backup-and-recovery)

## Logs and monitoring

Collect the API's structured route-template, status, duration and correlation-ID logs with bounded retention. The gateway omits raw access logs. Alert on dependency readiness, 5xx, expired leases, parser timeouts, retry depth, staging space, original-version mismatches and checkpoint age. Keep operational telemetry separate from custody and audit records. Limit log access and avoid logging request or response bodies. Monitor Redis persistence, PostgreSQL backup age, MinIO versioning and certificate expiry.

## Hosting options

| Option | Trade-offs |
| --- | --- |
| Private Linux VM with private volumes and backup storage | Lowest operational complexity and often lowest entry cost. The team owns OS patches, failover, encryption, proxy and recovery. A single VM is one failure domain. |
| Private app and worker VMs with managed PostgreSQL and Redis | Higher recurring charges and lower database operations burden. Confirm TLS, private connectivity, backups and supported provider failover. Provision a private exact-version object store and budget for storage, requests and egress. |
| Self-hosted private infrastructure | Direct custody and network control. Hardware, offsite backup and staff time dominate costs. The team must prove restore and service isolation. |

Before release, require successful immutable image builds, synthetic acquisition and byte-identical download through HTTPS, worker and object-store policy probes, restart and coordinated restore tests, hazard-free secret rotation, and a production ingress and logging review. Public provisioning requires separate approval.

## Phase 14 verification

- Built both final Dockerfiles with BuildKit and an approved local CA bundle. The first attempts encountered the VFS driver's disk limit. Sequential builds with temporary dependency staging succeeded after regenerable caches were cleared.
- The standalone web container returned 200 for the landing page and 404 for the development fixture as a non-root user. The shared Python image imported the API, read its migration configuration and computed the known SHA-256 of `abc` in a non-root, read-only, capability-dropped container with no network. The nginx configuration passed `nginx -t` under non-root constraints.
- The combined Compose overlay passed configuration validation. Isolated PostgreSQL and Redis services retained a synthetic SQL row and an AOF-backed key after restarts. The Redis service had no published ports. A local MinIO executable preserved a pinned synthetic version and its SHA-256 across restart. The same executable passed the storage-initializer test with API versioned reads and writes and an explicit version-delete denial.
- The configured MinIO registry denied the pull. A temporary image using the existing local executable started MinIO in Compose. The combined full-stack lifecycle and the in-container storage bootstrap could not run to completion because the Docker VFS driver ran out of disk while creating the containers. The component checks above do not establish coordinated recovery. The Phase 12 authenticated live lifecycle remains separate evidence.
- Frontend lint and type checking passed. The local backend run reported 16 passed and 14 skipped, with the service-dependent options disabled. Ruff passed on the modified Python sources. The workflow parsed locally and has not run on GitHub in this workspace. The disposable Phase 14 stack and service volumes were removed. No public infrastructure was provisioned.

## Gateway client identity

The Compose overlay pins the gateway at `172.30.216.2` on an internal ingress subnet. Verify the subnet does not conflict with deployment routing. If assigning another private subnet, set the fixed gateway address and API expectation together. Keep API ports unpublished. nginx sets one dedicated client-address header from its socket peer and clears generic forwarded identity. Where another ingress or NAT fronts nginx, verify whether distinct addresses survive. An approved external TLS edge needs a reviewed mechanism to preserve identity with a restricted and authenticated trust boundary. Configure private monitoring and bound readiness request frequency before shared access. [Current validation](LOCAL_DEPLOYMENT_VALIDATION.md)
