"""Retryable persisted-byte verification and bounded acquisition reconciliation."""

import argparse
import logging
from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import UUID, uuid4

from sqlalchemy import select

from .auth import IDLE
from .authorization import can_access
from .celery_app import create_celery
from .evidence import mark_terminal, pinned_object, read_version
from .health import Dependencies
from .jobs import INTEGRITY_TASK, due_integrity, verify_original
from .ledger_core import append
from .models import Case, Session, User
from .preservation_models import (
    Acquisition,
    AcquisitionFacts,
    Evidence,
    EvidenceIncident,
    EvidenceObject,
    Publication,
    StreamFacts,
    VerificationDispatch,
)
from .settings import Settings

TASK = "evinexus.verify_acquisition"
QUEUE = "preservation"
LEASE = timedelta(minutes=3)
MAX_ATTEMPTS = 4
log = logging.getLogger(__name__)


def claim(dep, attempt_id):
    with dep.sessions.begin() as db:
        job = db.get(VerificationDispatch, attempt_id, with_for_update=True)
        now = datetime.now(UTC)
        if not job or job.finished_at or (job.lease_until and job.lease_until > now):
            return None
        if job.attempt_count >= MAX_ATTEMPTS:
            # A previous process can expire during its last allowed read.
            return job.worker_token, True
        job.attempt_count += 1
        job.worker_token = uuid4()
        job.lease_until = now + LEASE
        job.available_at = job.lease_until
        return job.worker_token, False


def observe(dep, settings, attempt_id):
    with dep.sessions() as db:
        attempt = db.get(Acquisition, attempt_id)
        stream = db.get(StreamFacts, attempt_id)
        obj = db.get(EvidenceObject, attempt_id)
        if obj is None:
            # Stat the exact server-generated key once after an ambiguous write.
            stat = dep.storage.stat_object(attempt.bucket, attempt.object_key)
            if not stat.version_id or stat.version_id == "null":
                return None, None
            obj = pinned_object(settings.minio_endpoint, attempt, stream, stat.version_id)
        if obj.storage_namespace != settings.minio_endpoint or obj.bucket != dep.buckets[0]:
            return None, None
        db.expunge_all()
    try:
        verified = read_version(dep.storage, obj)
    except Exception:  # noqa: BLE001
        verified = None
    return obj, verified


def can_take_custody(db, actor, auth_session_id, case_id, now):
    active = db.get(Session, auth_session_id)
    return bool(
        active
        and active.user_id == actor
        and not active.revoked_at
        and now < min(active.absolute_expires_at, active.last_seen_at + IDLE)
        and can_access(db, actor, "evidence.acquire", case_id=case_id)
    )


def apply_observation(dep, attempt_id, fence, obj, verified, force_exhaustion=False):
    with dep.sessions.begin() as db:
        current = db.get(Acquisition, attempt_id)
        facts = db.get(AcquisitionFacts, attempt_id)
        candidate = current.accepted_by
        actor = candidate or facts.actor_id
        db.scalar(select(User.id).where(User.id == actor).with_for_update())
        case = db.get(Case, current.case_id, with_for_update=True)
        evidence = db.get(Evidence, current.evidence_id, with_for_update=True)
        attempt = db.get(Acquisition, attempt_id, with_for_update=True, populate_existing=True)
        job = db.get(VerificationDispatch, attempt_id, with_for_update=True)
        now = datetime.now(UTC)
        if (
            job.finished_at
            or job.worker_token != fence
            or attempt.state != "VERIFYING"
            or attempt.accepted_by != candidate
            or (not force_exhaustion and job.lease_until <= now)
        ):
            return
        if obj is not None and db.get(EvidenceObject, attempt_id) is None:
            db.add(obj)
            db.flush()
        declared_differs = (
            obj is not None
            and facts.declared_sha256 is not None
            and obj.sha256 != facts.declared_sha256
        )
        auth_session = attempt.accepting_session_id if candidate else facts.session_id
        if verified is False or (verified and declared_differs):
            code = "DECLARED_HASH_MISMATCH" if verified else "INTEGRITY_MISMATCH"
            mark_terminal(attempt, evidence, "MISMATCH", "QUARANTINED", code, now)
            db.add(EvidenceIncident(evidence_id=evidence.id, attempt_id=attempt_id, code=code))
        elif (
            verified
            and case.state == "OPEN"
            and can_take_custody(db, actor, auth_session, case.id, now)
        ):
            mark_terminal(attempt, evidence, "COMPLETE", "AVAILABLE", None, now)
            db.add(
                Publication(
                    evidence_id=evidence.id,
                    attempt_id=attempt_id,
                    accepted_by=actor,
                    published_at=now,
                )
            )
            append(
                db,
                "CUSTODY",
                evidence.id,
                "CUSTODY_INITIAL",
                attempt_id,
                actor,
                evidence_id=str(evidence.id),
                from_user_id=None,
                to_user_id=str(actor),
                collector_id=str(facts.actor_id),
            )
            append(
                db,
                "CASE",
                case.id,
                "ORIGINAL_PUBLISHED",
                attempt_id,
                actor,
                evidence_id=str(evidence.id),
            )
        elif verified and case.state == "OPEN":
            attempt.review_deadline = attempt.review_deadline or now + timedelta(minutes=30)
            attempt.accepted_by = attempt.accepting_session_id = attempt.acceptance_reason = None
            attempt.updated_at = now
        elif verified or job.attempt_count >= MAX_ATTEMPTS:
            code = "ACCESS_REVOKED" if verified else "PERSISTENCE_FAILED"
            state = "INTERRUPTED" if verified else "FAILED_PERSISTENCE"
            mark_terminal(attempt, evidence, state, "INCOMPLETE", code, now)
        else:
            job.available_at = now + timedelta(seconds=5 * (2 ** (job.attempt_count - 1)))
            job.lease_until, job.worker_token = None, None
            return
        job.finished_at = now


def verify_acquisition(dep, settings, attempt_id):
    claimed = claim(dep, attempt_id)
    if claimed is None:
        return
    fence, exhausted = claimed
    obj, verified = None, None
    if not exhausted:
        try:
            obj, verified = observe(dep, settings, attempt_id)
        except Exception:  # noqa: BLE001
            # Storage/client failure is retried without exposing object credentials or paths.
            log.warning("Persisted object lookup failed; retry scheduled")
    apply_observation(dep, attempt_id, fence, obj, verified, force_exhaustion=exhausted)


def worker_app():
    settings = Settings()
    worker = create_celery(settings.redis_url.get_secret_value())

    @worker.task(
        name=TASK, acks_late=True, reject_on_worker_lost=True, soft_time_limit=130, time_limit=150
    )
    def verify(attempt_id):
        dep = Dependencies(settings)
        try:
            verify_acquisition(dep, settings, UUID(attempt_id))
        finally:
            dep.close()

    @worker.task(
        name=INTEGRITY_TASK,
        acks_late=True,
        reject_on_worker_lost=True,
        soft_time_limit=130,
        time_limit=150,
    )
    def verify_current(job_id):
        dep = Dependencies(settings)
        try:
            verify_original(dep, settings, UUID(job_id))
        finally:
            dep.close()

    return worker


def reconcile_expired(dep):
    now = datetime.now(UTC)
    with dep.sessions() as db:
        stale = db.execute(
            select(Acquisition.id, Acquisition.case_id, Acquisition.evidence_id)
            .where(
                (Acquisition.state.in_(("CREATED", "STREAMING")) & (Acquisition.expires_at <= now))
                | ((Acquisition.state == "VERIFYING") & (Acquisition.review_deadline <= now)),
            )
            .order_by(Acquisition.expires_at, Acquisition.id)
            .limit(50)
        ).all()
    for attempt_id, case_id, evidence_id in stale:
        with dep.sessions.begin() as db:
            db.get(Case, case_id, with_for_update=True)
            evidence = db.get(Evidence, evidence_id, with_for_update=True)
            attempt = db.get(Acquisition, attempt_id, with_for_update=True)
            if attempt.state in {"CREATED", "STREAMING"} and attempt.expires_at <= now:
                if db.get(StreamFacts, attempt_id) is not None:
                    attempt.state, attempt.updated_at = "VERIFYING", now
                    db.add(VerificationDispatch(attempt_id=attempt_id, available_at=now))
                elif attempt.state == "CREATED":
                    mark_terminal(attempt, evidence, "EXPIRED", "INCOMPLETE", "UPLOAD_EXPIRED", now)
                else:
                    mark_terminal(
                        attempt, evidence, "INTERRUPTED", "INCOMPLETE", "UPLOAD_INTERRUPTED", now
                    )
            elif (
                attempt.state == "VERIFYING"
                and attempt.review_deadline
                and attempt.review_deadline <= now
            ):
                job = db.get(VerificationDispatch, attempt_id, with_for_update=True)
                job.finished_at = now
                mark_terminal(attempt, evidence, "INTERRUPTED", "INCOMPLETE", "ACCESS_REVOKED", now)


def relay_once(dep, broker):
    now = datetime.now(UTC)
    with dep.sessions.begin() as db:
        due = db.scalars(
            select(VerificationDispatch)
            .where(
                VerificationDispatch.finished_at.is_(None),
                VerificationDispatch.available_at <= now,
            )
            .order_by(VerificationDispatch.available_at, VerificationDispatch.attempt_id)
            .limit(20)
            .with_for_update(skip_locked=True)
        ).all()
        attempt_ids = [row.attempt_id for row in due]
        for row in due:
            # Redeliver until a worker durably records completion, including broker message loss.
            row.available_at = now + timedelta(seconds=20)
    deliveries = [(TASK, item) for item in attempt_ids] + [
        (INTEGRITY_TASK, item) for item in due_integrity(dep)
    ]
    for task, identifier in deliveries:
        try:
            broker.send_task(task, args=[str(identifier)], queue=QUEUE, retry=False)
        except Exception:  # noqa: BLE001
            log.warning("Preservation broker delivery failed; retry scheduled")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("worker", "relay"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.mode == "worker":
        worker_app().worker_main(
            ["worker", f"--queues={QUEUE}", "--concurrency=2", "--loglevel=INFO"]
        )
        return
    settings = Settings()
    dep = Dependencies(settings)
    try:
        with create_celery(settings.redis_url.get_secret_value()) as broker:
            while True:
                reconcile_expired(dep)
                relay_once(dep, broker)
                sleep(2)
    finally:
        dep.close()


if __name__ == "__main__":
    main()
