# Development infrastructure

The Compose stack binds PostgreSQL, Redis and optional MinIO to loopback. Use Docker Compose v2 on Linux or WSL2 with Docker integration. Keep `postgres/init.sh` in LF format, readable by the container user.

## Local services

From the repository root, copy `.env.example` to an ignored `.env` file and restrict its permissions, for example with `chmod 600 .env` on Linux. Generate a separate local secret for each account. `openssl rand -hex 32` produces a value suitable for any of the password fields and satisfies the Redis format. URL-encode credentials if using characters that have meaning in URLs.

| Variable | Local form and purpose |
| --- | --- |
| `EVINEXUS_DATABASE_URL` | `postgresql+psycopg://evi_runtime:<password>@127.0.0.1:55432/evinexus` for the API. |
| `EVINEXUS_MIGRATION_DATABASE_URL` | `postgresql+psycopg://evi_owner:<password>@127.0.0.1:55432/evinexus` for Alembic. |
| `EVINEXUS_REDIS_URL` | `redis://:<password>@127.0.0.1:56379/0` for readiness and Celery. |
| `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | Explicit local bootstrap credentials. The Compose profile requires a password of at least 16 characters. |
| `EVINEXUS_MINIO_ACCESS_KEY`, `EVINEXUS_MINIO_SECRET_KEY` | Separate readiness credentials for the two private buckets. |

```sh
docker compose --env-file .env -f infrastructure/compose.yaml config --quiet
docker compose --env-file .env -f infrastructure/compose.yaml up -d postgres redis
docker compose --env-file .env -f infrastructure/compose.yaml --profile object-store up -d minio
```

The PostgreSQL image creates the owner and runtime roles when its volume is first initialized. Editing `.env` alone leaves the existing database credentials in place. Redis requires password authentication and uses a private named volume for its append-only file. `EVINEXUS_MINIO_IMAGE` can select an approved image pin if the default registry is unavailable.

With an approved MinIO administrative client, create the configured originals and derived buckets as private buckets and enable versioning in both. Grant the API readiness identity `s3:GetBucketVersioning` on the two bucket resources. Object read, write, listing and deletion permissions are outside this probe. Use the bootstrap identity only to provision storage. The local stack is intended for synthetic data. Evidence storage policies and write identities are introduced with acquisition.
