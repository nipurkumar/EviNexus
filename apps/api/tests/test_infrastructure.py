import hashlib
import io
import os
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
import redis
from fastapi.testclient import TestClient
from minio import Minio
from minio.error import S3Error
from minio.versioningconfig import ENABLED, VersioningConfig
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from evinexus.celery_app import create_celery
from evinexus.health import Dependencies
from evinexus.main import create_app
from evinexus.models import Case, CaseMembership, Investigation, Role, Session, User

pytestmark = pytest.mark.integration


def test_role_catalog_and_case_constraints(owner_session):
    assert owner_session.scalar(select(Role.scope).where(Role.code == "ADMINISTRATOR")) == "GLOBAL"
    user = User(email=f"synthetic-{uuid4().hex}@example.test")
    owner_session.add(user)
    owner_session.flush()
    investigation = Investigation(owner_id=user.id, title="Synthetic review")
    owner_session.add(investigation)
    owner_session.flush()
    case = Case(investigation_id=investigation.id, title="Synthetic case")
    owner_session.add(case)
    owner_session.flush()

    with pytest.raises(IntegrityError), owner_session.begin_nested():
        owner_session.add(
            CaseMembership(
                case_id=case.id,
                user_id=user.id,
                role_code="ADMINISTRATOR",
                granted_by=user.id,
            )
        )
        owner_session.flush()

    baseline = CaseMembership(
        case_id=case.id,
        user_id=user.id,
        role_code="INVESTIGATOR",
        granted_by=user.id,
    )
    owner_session.add(baseline)
    owner_session.flush()
    with pytest.raises(IntegrityError), owner_session.begin_nested():
        owner_session.add(
            CaseMembership(
                case_id=case.id,
                user_id=user.id,
                role_code="AUDITOR",
                granted_by=user.id,
            )
        )
        owner_session.flush()

    now = datetime.now(UTC)
    with pytest.raises(IntegrityError), owner_session.begin_nested():
        owner_session.add(
            Session(
                user_id=user.id,
                token_digest=b"short",
                csrf_digest=bytes(32),
                created_at=now,
                authenticated_at=now,
                last_seen_at=now,
                absolute_expires_at=now + timedelta(hours=8),
            )
        )
        owner_session.flush()
    assert owner_session.scalar(text("SHOW timezone")) == "UTC"


def test_database_and_authenticated_broker(service_settings):
    deps = Dependencies(service_settings)
    try:
        assert deps.postgres_ready()
        assert deps.redis_ready()
        broker_url = service_settings.redis_url.get_secret_value()
        broker = urlsplit(broker_url)
        with (
            redis.Redis(
                host=broker.hostname,
                port=broker.port or 6379,
                ssl=broker.scheme == "rediss",
                socket_timeout=2,
            ) as anonymous,
            pytest.raises(redis.AuthenticationError),
        ):
            anonymous.ping()
        with create_celery(broker_url) as celery, celery.connection_for_read() as connection:
            connection.ensure_connection(max_retries=0)
            assert connection.connected
        with deps.sessions() as session:
            assert session.scalar(text("SELECT current_user")) == "evi_runtime"
            with pytest.raises(DBAPIError, match="permission denied"):
                session.execute(text("DELETE FROM cases WHERE false"))
    finally:
        deps.close()


def test_minio_versioned_byte_round_trip_and_api_readiness(service_settings):
    if os.getenv("EVINEXUS_RUN_STORAGE_TEST") != "1":
        pytest.skip("Set EVINEXUS_RUN_STORAGE_TEST=1 for a disposable MinIO server")
    suffix = uuid4().hex
    settings = service_settings.model_copy(
        update={
            "originals_bucket": f"test-originals-{suffix}",
            "derived_bucket": f"test-derived-{suffix}",
        }
    )
    deps = Dependencies(settings)
    buckets = []
    versions = []
    key = "synthetic/check.txt"
    first = b"synthetic revision one"
    second = b"synthetic revision two"
    try:
        for bucket in deps.buckets:
            deps.storage.make_bucket(bucket)
            buckets.append(bucket)
        assert not deps.minio_ready()
        for bucket in buckets:
            deps.storage.set_bucket_versioning(bucket, VersioningConfig(ENABLED))
        for content in (first, second):
            result = deps.storage.put_object(buckets[0], key, io.BytesIO(content), len(content))
            assert result.version_id
            versions.append(result.version_id)
        assert versions[0] != versions[1]

        for version, expected in zip(versions, (first, second), strict=True):
            stream = deps.storage.get_object(buckets[0], key, version_id=version)
            try:
                payload = stream.read()
                assert payload == expected
                assert hashlib.sha256(payload).digest() == hashlib.sha256(expected).digest()
            finally:
                stream.close()
                stream.release_conn()

        anonymous = Minio(settings.minio_endpoint, secure=settings.minio_secure, region="us-east-1")
        with pytest.raises(S3Error, match="AccessDenied"):
            anonymous.get_object(buckets[0], key, version_id=versions[0])

        with TestClient(create_app(lambda: settings)) as http:
            result = http.get("/api/v1/health/ready")
        assert result.status_code == 200
        assert set(result.json()["dependencies"].values()) == {"ready"}
    finally:
        for version in versions:
            deps.storage.remove_object(buckets[0], key, version_id=version)
        for bucket in reversed(buckets):
            deps.storage.remove_bucket(bucket)
        deps.close()
