from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .settings import Settings

SCHEMA_REVISION = "0006_forensic_engine"


def engine_for(url: str) -> Engine:
    return create_engine(
        url,
        echo=False,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_timeout=3,
        connect_args={"connect_timeout": 3, "options": "-c timezone=UTC -c statement_timeout=3000"},
    )


def make_sessions(settings: Settings) -> sessionmaker[Session]:
    return sessionmaker(
        engine_for(settings.database_url.get_secret_value()), expire_on_commit=False
    )
