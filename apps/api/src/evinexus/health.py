"""Real dependency readiness probes with bounded network waits."""

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from typing import Literal

import redis
from minio import Minio
from pydantic import BaseModel
from sqlalchemy import text
from urllib3 import PoolManager, Timeout

from .database import SCHEMA_REVISION, make_sessions
from .settings import Settings


class DependencyState(BaseModel):
    postgresql: Literal["ready", "unavailable"]
    redis: Literal["ready", "unavailable"]
    minio: Literal["ready", "unavailable"]


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    dependencies: DependencyState


class Dependencies:
    def __init__(self, settings: Settings):
        self.sessions = make_sessions(settings)
        self.evidence_spool_slots = BoundedSemaphore(2)
        self.broker = redis.Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_connect_timeout=2,
            socket_timeout=2,
            retry=redis.retry.Retry(redis.backoff.NoBackoff(), 0),
        )
        self.http = PoolManager(timeout=Timeout(connect=2, read=2), retries=False)
        self.storage = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key.get_secret_value(),
            secret_key=settings.minio_secret_key.get_secret_value(),
            secure=settings.minio_secure,
            region="us-east-1",
            http_client=self.http,
        )
        self.buckets = (settings.originals_bucket, settings.derived_bucket)

    def close(self) -> None:
        self.sessions.kw["bind"].dispose()
        self.broker.close()
        self.http.clear()

    def postgres_ready(self) -> bool:
        with self.sessions() as session:
            versions = session.scalars(text("SELECT version_num FROM public.alembic_version")).all()
            return versions == [SCHEMA_REVISION]

    def redis_ready(self) -> bool:
        return self.broker.ping() is True

    def minio_ready(self) -> bool:
        return all(
            self.storage.get_bucket_versioning(name).status == "Enabled" for name in self.buckets
        )

    def readiness(self) -> Readiness:
        def probe(check):
            try:
                return "ready" if check() else "unavailable"
            except Exception:  # noqa: BLE001
                # Exceptions from third-party clients can contain credentials, paths or server data.
                return "unavailable"

        with ThreadPoolExecutor(max_workers=3) as probes:
            db, redis_status, storage = probes.map(
                probe,
                (self.postgres_ready, self.redis_ready, self.minio_ready),
            )
        result = DependencyState(postgresql=db, redis=redis_status, minio=storage)
        return Readiness(
            status="ready"
            if all(v == "ready" for v in result.model_dump().values())
            else "unavailable",
            dependencies=result,
        )
