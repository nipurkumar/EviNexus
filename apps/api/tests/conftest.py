import ipaddress
import os
from urllib.parse import urlsplit

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from evinexus.database import engine_for
from evinexus.settings import Settings


@pytest.fixture
def test_settings():
    # Syntactically valid configuration for offline HTTP tests.
    return Settings(
        environment="test",
        database_url="postgresql+psycopg://unused:offline@127.0.0.1:1/offline",
        redis_url="redis://:offline@127.0.0.1:1/0",
        minio_endpoint="127.0.0.1:1",
        minio_access_key="unused",
        minio_secret_key="offline",
        minio_secure=False,
    )


def require_loopback(host: str | None):
    if host != "localhost" and (host is None or not ipaddress.ip_address(host).is_loopback):
        pytest.fail("Integration tests require loopback development endpoints")


@pytest.fixture(scope="session")
def service_settings():
    if os.getenv("EVINEXUS_RUN_INTEGRATION") != "1":
        pytest.skip("Set EVINEXUS_RUN_INTEGRATION=1 for disposable local services")
    settings = Settings()
    if settings.environment != "test":
        pytest.fail("Integration tests require EVINEXUS_ENVIRONMENT=test")
    require_loopback(make_url(settings.database_url.get_secret_value()).host)
    require_loopback(urlsplit(settings.redis_url.get_secret_value()).hostname)
    require_loopback(urlsplit(f"//{settings.minio_endpoint}").hostname)
    return settings


@pytest.fixture
def owner_session(service_settings):
    url = os.environ["EVINEXUS_MIGRATION_DATABASE_URL"]
    database = make_url(url)
    require_loopback(database.host)
    if database.username != "evi_owner" or database.database != "evinexus":
        pytest.fail("Schema tests require the disposable Compose database owner")
    engine = engine_for(url)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                yield session
            transaction.rollback()
    finally:
        engine.dispose()
