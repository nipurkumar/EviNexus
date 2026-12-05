"""Worker transport configuration. Task handlers are introduced in later batches."""

import os
import ssl

from celery import Celery
from pydantic import SecretStr

from .settings import Settings


def create_celery(broker_url: str) -> Celery:
    Settings.require_redis(SecretStr(broker_url))
    environment = os.getenv("EVINEXUS_ENVIRONMENT", "production")
    if environment not in {"development", "test", "production"}:
        raise ValueError("invalid Celery environment")
    if environment == "production" and not broker_url.startswith("rediss://"):
        raise ValueError("production Celery requires rediss")
    worker = Celery("evinexus", broker=broker_url)
    worker.conf.update(
        accept_content=["json"],
        task_serializer="json",
        task_ignore_result=True,
        result_backend=None,
        broker_connection_retry_on_startup=True,
        broker_connection_timeout=3,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )
    if broker_url.startswith("rediss://"):
        worker.conf.broker_use_ssl = {
            "ssl_cert_reqs": ssl.CERT_REQUIRED,
            "ssl_check_hostname": True,
        }
    return worker


def from_environment() -> Celery:
    """Entry point for Celery's app factory syntax."""
    return create_celery(os.environ["EVINEXUS_REDIS_URL"])
