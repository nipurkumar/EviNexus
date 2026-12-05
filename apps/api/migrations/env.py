import os

from alembic import context
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from evinexus import (
    operations_models,  # noqa: F401
    preservation_models,  # noqa: F401
)
from evinexus.database import engine_for
from evinexus.models import Base
from evinexus.settings import Settings


def run() -> None:
    credential = SecretStr(os.environ.get("EVINEXUS_MIGRATION_DATABASE_URL", ""))
    url = Settings.require_postgres(credential).get_secret_value()
    environment = os.environ.get("EVINEXUS_ENVIRONMENT", "production")
    if environment not in {"development", "test", "production"}:
        raise ValueError("invalid migration environment")
    if environment == "production" and make_url(url).query.get("sslmode") != "verify-full":
        raise ValueError("production PostgreSQL migrations require sslmode=verify-full")
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = engine_for(url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=Base.metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run()
