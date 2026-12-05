"""Dedicated relay and fenced supervisors for forensic analysis jobs."""

import argparse
import hashlib
import io
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import randbelow
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from typing import Literal
from uuid import UUID, uuid4

import rfc8785
from minio import Minio
from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from urllib3 import PoolManager, Timeout

from .authorization import can_access
from .celery_app import create_celery
from .database import engine_for
from .forensics.profile import CONFIG_SHA256, INPUT_LIMIT, PROFILE, PROFILE_CONFIG, VERSION
from .forensics.runner import CHUNK, compare_labels, parse_staged, sha256_stream
from .jobs import incident
from .ledger_core import append
from .models import Case
from .operations_models import DerivedArtifact, Finding, OperationalJob
from .preservation_models import (
    AcquisitionFacts,
    Evidence,
    EvidenceObject,
    Publication,
    duplicate_candidates,
)

TASK = "evinexus.analyze_original"
QUEUE = "forensic-analysis"
ACTIVE = ("QUEUED", "RUNNING", "RETRY_WAIT")
RETRIES = (5, 30, 120)
LEASE = timedelta(seconds=145)
log = logging.getLogger(__name__)


class RelaySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVINEXUS_FORENSIC_", hide_input_in_errors=True)
    environment: Literal["development", "test", "production"] = Field(
        default="production", validation_alias="EVINEXUS_ENVIRONMENT"
    )
    relay_database_url: SecretStr
    redis_url: SecretStr

    def require_transport(self, database_url):
        dsn = make_url(database_url.get_secret_value())
        if (
            dsn.drivername != "postgresql+psycopg"
            or not dsn.host
            or not dsn.username
            or not dsn.password
        ):
            raise ValueError("Forensics requires a separate authenticated PostgreSQL identity")
        if self.environment == "production" and (
            dsn.query.get("sslmode") != "verify-full"
            or not self.redis_url.get_secret_value().startswith("rediss://")
        ):
            raise ValueError("Verified transport is required")


class ForensicSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="EVINEXUS_FORENSIC_", hide_input_in_errors=True)
    environment: Literal["development", "test", "production"] = Field(
        default="production", validation_alias="EVINEXUS_ENVIRONMENT"
    )
    database_url: SecretStr
    redis_url: SecretStr
    minio_endpoint: str = Field(
        validation_alias=AliasChoices("EVINEXUS_FORENSIC_MINIO_ENDPOINT", "EVINEXUS_MINIO_ENDPOINT")
    )
    minio_secure: bool = Field(
        default=True,
        validation_alias=AliasChoices("EVINEXUS_FORENSIC_MINIO_SECURE", "EVINEXUS_MINIO_SECURE"),
    )
    storage_namespace: str | None = None
    originals_bucket: str = "evinexus-originals"
    derived_bucket: str = "evinexus-derived"
    original_access_key: SecretStr
    original_secret_key: SecretStr
    artifact_access_key: SecretStr
    artifact_secret_key: SecretStr

    @property
    def pinned_namespace(self):
        return self.storage_namespace or self.minio_endpoint

    @model_validator(mode="after")
    def enforce(self):
        RelaySettings.require_transport(self, self.database_url)
        if (
            self.original_access_key == self.artifact_access_key
            or self.originals_bucket == self.derived_bucket
        ):
            raise ValueError("Separate original and artifact identities are required")
        if self.environment == "production" and not self.minio_secure:
            raise ValueError("Verified MinIO transport is required")
        if any(
            not item.get_secret_value()
            for item in (
                self.original_access_key,
                self.original_secret_key,
                self.artifact_access_key,
                self.artifact_secret_key,
            )
        ):
            raise ValueError("Both storage credentials are required")
        return self


@dataclass(frozen=True)
class Claim:
    fence: UUID
    case_id: UUID
    original: EvidenceObject
    filename: str
    declared_mime: str | None
    exhausted: bool


@dataclass(frozen=True)
class Artifact:
    key: str
    version: str
    sha256: bytes
    size: int


def checked_sessions(url, group):
    engine = engine_for(url.get_secret_value())
    try:
        with engine.connect() as db:
            authorized = db.scalar(
                text("""
                SELECT pg_has_role(current_user, :group, 'USAGE')
                   AND NOT pg_has_role(current_user, 'evi_runtime', 'MEMBER')
                   AND NOT pg_has_role(current_user, 'evi_owner', 'MEMBER')
                   AND NOT (SELECT rolsuper OR rolcreaterole OR rolbypassrls
                            FROM pg_roles WHERE rolname = current_user)
            """),
                {"group": group},
            )
            if not authorized:
                raise RuntimeError("A restricted forensic PostgreSQL login is required")
    except BaseException:
        engine.dispose()
        raise
    return engine, sessionmaker(engine, expire_on_commit=False)


def locked_job(db, job_id):
    db.execute(text("SELECT public.lock_analysis_scope(:job)"), {"job": job_id})
    job = db.get(OperationalJob, job_id, with_for_update=True)
    if not job or job.kind != "ANALYSIS":
        return None, None
    return job, db.get(Evidence, job.evidence_id)


def permitted(db, job, evidence):
    case = db.get(Case, evidence.case_id)
    original = db.get(Publication, evidence.id)
    return bool(
        case.state == "OPEN"
        and evidence.state == "AVAILABLE"
        and original
        and original.attempt_id == job.attempt_id
        and can_access(db, job.requested_by, "analysis.run", case_id=case.id)
    )


def terminal(db, job, evidence, state, code, now):
    job.state, job.finished_at, job.failure_code = state, now, code
    job.retry_after_at = job.lease_until = job.fence = None
    append(
        db,
        "CASE",
        evidence.case_id,
        "ANALYSIS_FINISHED",
        job.correlation_id,
        None,
        evidence_id=str(evidence.id),
        job_id=str(job.id),
        state=state,
        failure_code=code,
    )


def claim_job(sessions, job_id):
    with sessions.begin() as db:
        job, evidence = locked_job(db, job_id)
        now = datetime.now(UTC)
        if (
            job is None
            or job.state not in ACTIVE
            or (job.lease_until is not None and job.lease_until > now)
            or (job.retry_after_at is not None and job.retry_after_at > now)
        ):
            return None
        if not permitted(db, job, evidence):
            terminal(db, job, evidence, "CANCELLED", "ACCESS_REVOKED", now)
            return None
        if job.analysis_config_sha256 != CONFIG_SHA256:
            terminal(db, job, evidence, "FAILED", "UNSUPPORTED_FORMAT", now)
            return None
        exhausted = job.attempts >= len(RETRIES) + 1
        if not exhausted:
            job.attempts += 1
        job.state, job.fence = "RUNNING", uuid4()
        job.lease_until = job.available_at = now + LEASE
        job.retry_after_at = None
        original = db.get(EvidenceObject, job.attempt_id)
        facts = db.execute(
            select(AcquisitionFacts.filename, AcquisitionFacts.declared_mime_type).where(
                AcquisitionFacts.id == job.attempt_id
            )
        ).one()
        return Claim(
            job.fence,
            evidence.case_id,
            original,
            facts.filename,
            facts.declared_mime_type,
            exhausted,
        )


def stage_original(client, claim, path):
    original = claim.original
    readback = client.get_object(
        original.bucket, original.object_key, version_id=original.version_id
    )
    limit = monotonic() + 40
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("xb") as file:
            for chunk in readback.stream(CHUNK):
                if monotonic() > limit:
                    raise TimeoutError("Original read deadline exceeded")
                size += len(chunk)
                if size > original.size_bytes:
                    return False
                digest.update(chunk)
                file.write(chunk)
    finally:
        readback.close()
        readback.release_conn()
    if (digest.digest(), size) != (original.sha256, original.size_bytes):
        return False
    with path.open("rb") as staged:
        return sha256_stream(staged) == (original.sha256, original.size_bytes)


def findings(result, claim, warnings):
    original = claim.original
    suffix = Path(claim.filename).suffix.lower()[:32]
    data = [
        (
            "signature",
            {
                "Detected format": result.format,
                "SHA-256": original.sha256.hex(),
                "Verified byte size": str(original.size_bytes),
            },
        ),
        (
            "mime",
            {
                "Detected MIME": result.mime,
                "Declared MIME": claim.declared_mime or "Not supplied",
                "Filename extension": suffix
                if suffix.isascii() and suffix.isprintable() and suffix
                else "Unavailable",
                "Comparison": ", ".join(warnings) if warnings else "No recorded mismatch",
            },
        ),
    ]
    if result.metadata:
        kind = {"JPEG": "image_metadata", "PNG": "image_metadata", "PDF": "pdf_metadata"}.get(
            result.format,
            "office_metadata",
        )
        data.append((kind, result.metadata))
    if result.exif:
        data.append(("exif", result.exif))
    return [
        (kind, [{"name": name, "value": value} for name, value in values.items()])
        for kind, values in data
    ]


def diagnostics(result, warnings):
    return {
        "detected_format": result.format if result else None,
        "detected_mime": result.mime if result else None,
        "warnings": warnings,
        "tools": result.tools if result else {},
    }


def artifact_payload(job_id, claim, result, warnings, result_findings):
    return rfc8785.dumps(
        {
            "schema_version": 1,
            "profile": PROFILE_CONFIG,
            "config_sha256": CONFIG_SHA256,
            "job_id": str(job_id),
            "source_evidence_id": str(claim.original.evidence_id),
            "source_attempt_id": str(claim.original.attempt_id),
            "input_sha256": claim.original.sha256.hex(),
            "input_size_bytes": claim.original.size_bytes,
            "processed_at": datetime.now(UTC).isoformat(),
            "diagnostics": diagnostics(result, warnings),
            "findings": [{"kind": kind, "fields": fields} for kind, fields in result_findings],
        }
    )


def write_artifact(client, bucket, job_id, claim, payload):
    key = f"derived/analysis/{job_id.hex}/{claim.fence.hex}.json"
    uploaded = client.put_object(
        bucket, key, io.BytesIO(payload), len(payload), content_type="application/json"
    )
    if not uploaded.version_id or uploaded.version_id == "null":
        raise RuntimeError("Derived storage versioning is required")
    return Artifact(key, uploaded.version_id, hashlib.sha256(payload).digest(), len(payload))


def finish(
    sessions,
    settings,
    job_id,
    claim,
    *,
    result=None,
    warnings=(),
    artifact=None,
    result_findings=(),
    mismatch=False,
    storage_issue=False,
    oversize=False,
):
    with sessions.begin() as db:
        job, evidence = locked_job(db, job_id)
        now = datetime.now(UTC)
        if (
            job is None
            or job.state != "RUNNING"
            or job.fence != claim.fence
            or job.lease_until <= now
        ):
            return
        if not permitted(db, job, evidence):
            terminal(db, job, evidence, "CANCELLED", "ACCESS_REVOKED", now)
            return
        job.analysis_diagnostics = diagnostics(result, list(warnings))
        if mismatch:
            evidence.state = "QUARANTINED"
            evidence.row_version += 1
            incident(db, evidence, job.attempt_id, "INTEGRITY_MISMATCH", now)
            terminal(db, job, evidence, "FAILED", "INTEGRITY_MISMATCH", now)
        elif oversize:
            terminal(db, job, evidence, "FAILED", "UNSUPPORTED_FORMAT", now)
        elif storage_issue or claim.exhausted:
            if job.attempts <= len(RETRIES) and not claim.exhausted:
                job.state = "RETRY_WAIT"
                backoff = RETRIES[job.attempts - 1] + randbelow(1000) / 1000
                job.available_at = job.retry_after_at = now + timedelta(seconds=backoff)
                job.fence = job.lease_until = None
            else:
                terminal(db, job, evidence, "FAILED", "RETRY_EXHAUSTED", now)
        elif result.status != "SUCCEEDED":
            code = (
                "UNSUPPORTED_FORMAT"
                if result.status == "UNSUPPORTED"
                else ("TIME_LIMIT" if result.warning == "PARSER_TIMEOUT" else "PARSER_FAILED")
            )
            terminal(db, job, evidence, result.status, code, now)
        elif artifact is not None:
            db.add_all(
                [
                    Finding(
                        job_id=job.id, ordinal=index, kind=kind, schema_version=1, fields=fields
                    )
                    for index, (kind, fields) in enumerate(result_findings, 1)
                ]
            )
            db.add(
                DerivedArtifact(
                    created_at=now,
                    job_id=job.id,
                    sha256=artifact.sha256,
                    size_bytes=artifact.size,
                    media_type="application/json",
                    tool=PROFILE,
                    tool_version=VERSION,
                    storage_namespace=settings.pinned_namespace,
                    bucket=settings.derived_bucket,
                    object_key=artifact.key,
                    version_id=artifact.version,
                )
            )
            terminal(db, job, evidence, "SUCCEEDED", None, now)


def execute(sessions, settings, reader, writer, job_id):
    claim = claim_job(sessions, job_id)
    if claim is None:
        return
    if claim.exhausted:
        finish(sessions, settings, job_id, claim, warnings=["LEASE_EXHAUSTED"])
        return
    original = claim.original
    if original.size_bytes > INPUT_LIMIT:
        finish(sessions, settings, job_id, claim, oversize=True, warnings=["INPUT_LIMIT"])
        return
    if (
        original.bucket != settings.originals_bucket
        or original.storage_namespace != settings.pinned_namespace
    ):
        finish(
            sessions,
            settings,
            job_id,
            claim,
            storage_issue=True,
            warnings=["ORIGINAL_SCOPE_UNAVAILABLE"],
        )
        return
    with TemporaryDirectory(prefix="evinexus-forensics-") as directory:
        cwd = Path(directory)
        staged = cwd / "input"
        try:
            matched = stage_original(reader, claim, staged)
        except Exception:  # noqa: BLE001
            finish(
                sessions,
                settings,
                job_id,
                claim,
                storage_issue=True,
                warnings=["ORIGINAL_READ_FAILED"],
            )
            return
        if not matched:
            finish(
                sessions,
                settings,
                job_id,
                claim,
                mismatch=True,
                warnings=["INPUT_INTEGRITY_MISMATCH"],
            )
            return
        with staged.open("rb") as file:
            result = parse_staged(file, cwd)
    warnings = ([result.warning] if result.warning else []) + compare_labels(
        result, claim.filename, claim.declared_mime
    )
    if result.status != "SUCCEEDED":
        finish(sessions, settings, job_id, claim, result=result, warnings=warnings)
        return
    observations = findings(result, claim, warnings)
    with sessions() as db:
        candidate = duplicate_candidates(
            original.evidence_id, claim.case_id, original.sha256, original.size_bytes
        )
        if db.scalar(select(candidate.exists())):
            observations.append(
                (
                    "duplicate",
                    [
                        {
                            "name": "Observation",
                            "value": "At least one separately acquired item in this case has the same verified SHA-256 and byte size.",
                        }
                    ],
                )
            )
    payload = artifact_payload(job_id, claim, result, warnings, observations)
    try:
        artifact = write_artifact(writer, settings.derived_bucket, job_id, claim, payload)
    except Exception:  # noqa: BLE001
        finish(
            sessions,
            settings,
            job_id,
            claim,
            result=result,
            storage_issue=True,
            warnings=[*warnings, "ARTIFACT_WRITE_FAILED"],
        )
        return
    finish(
        sessions,
        settings,
        job_id,
        claim,
        result=result,
        warnings=warnings,
        artifact=artifact,
        result_findings=observations,
    )


def storage(settings, pool, access, secret):
    return Minio(
        settings.minio_endpoint,
        secure=settings.minio_secure,
        region="us-east-1",
        access_key=access.get_secret_value(),
        secret_key=secret.get_secret_value(),
        http_client=pool,
    )


def worker_app():
    settings = ForensicSettings()
    worker = create_celery(settings.redis_url.get_secret_value())
    worker.conf.worker_enable_remote_control = False

    @worker.task(
        name=TASK, acks_late=True, reject_on_worker_lost=True, soft_time_limit=105, time_limit=120
    )
    def analyze(job_id):
        pool = PoolManager(timeout=Timeout(connect=2, read=3), retries=False)
        engine, sessions = checked_sessions(settings.database_url, "evi_forensic_worker")
        try:
            reader = storage(
                settings, pool, settings.original_access_key, settings.original_secret_key
            )
            writer = storage(
                settings, pool, settings.artifact_access_key, settings.artifact_secret_key
            )
            execute(sessions, settings, reader, writer, UUID(job_id))
        finally:
            engine.dispose()
            pool.clear()

    return worker


def relay_once(sessions, broker):
    now = datetime.now(UTC)
    with sessions.begin() as db:
        rows = db.scalars(
            select(OperationalJob.id)
            .where(
                OperationalJob.kind == "ANALYSIS",
                OperationalJob.state.in_(ACTIVE),
                OperationalJob.available_at <= now,
            )
            .order_by(OperationalJob.available_at, OperationalJob.id)
            .limit(20)
            .with_for_update(skip_locked=True)
        ).all()
        if rows:
            db.execute(
                text(
                    "UPDATE public.operational_jobs SET available_at = :next WHERE id = ANY(:ids)"
                ),
                {"next": now + timedelta(seconds=20), "ids": list(rows)},
            )
    for job_id in rows:
        try:
            broker.send_task(TASK, args=[str(job_id)], queue=QUEUE, retry=False)
        except Exception:  # noqa: BLE001
            log.warning("Forensic analysis delivery deferred")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("worker", "relay"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.mode == "worker":
        worker_app().worker_main(
            [
                "worker",
                f"--queues={QUEUE}",
                "--concurrency=1",
                "--loglevel=INFO",
                "--without-gossip",
                "--without-mingle",
            ]
        )
        return
    settings = RelaySettings()
    settings.require_transport(settings.relay_database_url)
    engine, sessions = checked_sessions(settings.relay_database_url, "evi_forensic_relay")
    try:
        with create_celery(settings.redis_url.get_secret_value()) as broker:
            while True:
                relay_once(sessions, broker)
                sleep(2)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
