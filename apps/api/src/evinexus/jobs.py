"""Case-authorized processing records and real asynchronous integrity observations."""

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import select

from .auth import AuthError
from .authorization import can_access
from .evidence import evidence_in_case, measure_version
from .forensics.profile import CONFIG_SHA256
from .ledger_core import append, case_event
from .models import Case, User
from .operations_models import OperationalJob, QuarantineReview
from .preservation_models import Evidence, EvidenceIncident, EvidenceObject, Publication
from .workspace import (
    CSRF,
    Cookie,
    Cursor,
    Input,
    Key,
    Limit,
    Order,
    Page,
    Reason,
    authorized,
    command_result,
    conflict,
    paginate,
    receipt,
    unavailable,
)

router = APIRouter(prefix="/api/v1")
ACTIVE = ("QUEUED", "RUNNING", "RETRY_WAIT")
INTEGRITY_TASK = "evinexus.verify_original"
IntegrityState = Literal["QUEUED", "RUNNING", "RETRY_WAIT", "COMPLETE", "FAILED", "CANCELLED"]
AnalysisState = Literal[
    "QUEUED", "RUNNING", "RETRY_WAIT", "SUCCEEDED", "UNSUPPORTED", "FAILED", "CANCELLED"
]


class JobView(BaseModel):
    id: UUID
    created_at: datetime
    evidence_id: UUID
    finished_at: datetime | None
    failure_code: str | None


class IntegrityView(JobView):
    state: IntegrityState
    outcome: Literal["MATCH", "MISMATCH", "UNAVAILABLE"] | None
    observed_sha256: str | None
    observed_size_bytes: int | None


class AnalysisDiagnostics(BaseModel):
    detected_format: str | None = None
    detected_mime: str | None = None
    warnings: list[str]
    tools: dict[str, str]


class AnalysisView(JobView):
    state: AnalysisState
    profile: Literal["FILE_METADATA_V1"] = "FILE_METADATA_V1"
    attempts: int
    profile_version: str = "1"
    input_sha256: str
    config_sha256: str
    diagnostics: AnalysisDiagnostics | None = None


class AnalysisInput(Input):
    profile: Literal["FILE_METADATA_V1"]


def job_view(db, job):
    values = {
        "id": job.id,
        "created_at": job.created_at,
        "evidence_id": job.evidence_id,
        "finished_at": job.finished_at,
        "failure_code": job.failure_code,
        "state": job.state,
    }
    if job.kind == "INTEGRITY":
        return IntegrityView(
            **values,
            outcome=job.outcome,
            observed_size_bytes=job.observed_size_bytes,
            observed_sha256=job.observed_sha256.hex() if job.observed_sha256 else None,
        )
    obj = db.get(EvidenceObject, job.attempt_id)
    return AnalysisView(
        **values,
        attempts=job.attempts,
        input_sha256=obj.sha256.hex(),
        config_sha256=job.analysis_config_sha256
        or hashlib.sha256(b'{"profile":"FILE_METADATA_V1","version":"1"}').hexdigest(),
        diagnostics=job.analysis_diagnostics,
    )


def pinned_input(db, evidence, kind):
    publication = db.get(Publication, evidence.id)
    if publication:
        return publication.attempt_id
    if kind == "INTEGRITY" and evidence.state == "QUARANTINED":
        return db.scalar(
            select(EvidenceIncident.attempt_id)
            .join(
                EvidenceObject,
                EvidenceObject.attempt_id == EvidenceIncident.attempt_id,
            )
            .where(
                EvidenceIncident.evidence_id == evidence.id, EvidenceIncident.closed_at.is_(None)
            )
        )
    return None


def save_result(entry, view, response, location=None):
    if location:
        response.headers["Location"] = location
    entry.response = {
        "body": view.model_dump(mode="json"),
        "headers": {"Location": location} if location else {},
    }
    return view


def queue(db, evidence, attempt_id, actor_id, correlation_id, kind):
    if db.scalar(
        select(OperationalJob.id).where(
            OperationalJob.kind == kind,
            OperationalJob.evidence_id == evidence.id,
            OperationalJob.attempt_id == attempt_id,
            OperationalJob.state.in_(ACTIVE),
        )
    ):
        raise conflict()
    job = OperationalJob(
        kind=kind,
        evidence_id=evidence.id,
        attempt_id=attempt_id,
        requested_by=actor_id,
        correlation_id=correlation_id,
        available_at=datetime.now(UTC),
        analysis_config_sha256=CONFIG_SHA256 if kind == "ANALYSIS" else None,
    )
    db.add(job)
    db.flush()
    return job


def request_job(evidence_id, request, response, cookie, csrf, key, kind, body):
    permission = "integrity.verify" if kind == "INTEGRITY" else "analysis.run"
    schema = IntegrityView if kind == "INTEGRITY" else AnalysisView
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        evidence, case = evidence_in_case(db, user.id, evidence_id, permission, lock=True)
        entry, replay = receipt(db, request, user.id, evidence.id, key, body)
        if replay:
            return command_result(entry, True, response, schema)
        attempt_id = pinned_input(db, evidence, kind)
        if not attempt_id or (
            kind == "ANALYSIS" and (case.state != "OPEN" or evidence.state != "AVAILABLE")
        ):
            raise conflict()
        job = queue(db, evidence, attempt_id, user.id, request.state.correlation_id, kind)
        case_event(
            db,
            request,
            case.id,
            f"{kind}_REQUESTED",
            user.id,
            evidence_id=str(evidence.id),
            job_id=str(job.id),
        )
        prefix = "integrity-checks" if kind == "INTEGRITY" else "analysis-jobs"
        return save_result(entry, job_view(db, job), response, f"/api/v1/{prefix}/{job.id}")


@router.post(
    "/evidence/{evidenceId}/integrity-checks", status_code=202, operation_id="requestIntegrityCheck"
)
def request_integrity(
    evidenceId: UUID, request: Request, response: Response, cookie: Cookie, csrf: CSRF, key: Key
) -> IntegrityView:
    return request_job(evidenceId, request, response, cookie, csrf, key, "INTEGRITY", Input())


@router.post(
    "/evidence/{evidenceId}/analysis-jobs", status_code=202, operation_id="requestAnalysis"
)
def request_analysis(
    evidenceId: UUID,
    body: AnalysisInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> AnalysisView:
    return request_job(evidenceId, request, response, cookie, csrf, key, "ANALYSIS", body)


def jobs_page(evidence_id, request, cookie, limit, cursor, sort, state, kind):
    permission, schema = (
        ("integrity.read", IntegrityView)
        if kind == "INTEGRITY"
        else ("analysis.read", AnalysisView)
    )
    with authorized(request, cookie) as (db, _, user):
        evidence_in_case(db, user.id, evidence_id, permission)
        query = select(OperationalJob).where(
            OperationalJob.evidence_id == evidence_id, OperationalJob.kind == kind
        )
        if state:
            query = query.where(OperationalJob.state == state)
        return paginate(
            db,
            request,
            query,
            user.id,
            schema,
            (OperationalJob.created_at, OperationalJob.id),
            limit,
            cursor,
            sort,
            state,
            project=lambda row: job_view(db, row),
        )


@router.get("/evidence/{evidenceId}/integrity-checks", operation_id="listIntegrityChecks")
def integrity_checks(
    evidenceId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: IntegrityState | None = None,
) -> Page[IntegrityView]:
    return jobs_page(evidenceId, request, cookie, limit, cursor, sort, state, "INTEGRITY")


@router.get("/evidence/{evidenceId}/analysis-jobs", operation_id="listAnalysis")
def analysis_jobs(
    evidenceId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: AnalysisState | None = None,
) -> Page[AnalysisView]:
    return jobs_page(evidenceId, request, cookie, limit, cursor, sort, state, "ANALYSIS")


def resolve_job(db, user_id, job_id, kind, permission, *, lock=False):
    job = db.get(OperationalJob, job_id)
    if job is None or job.kind != kind:
        raise unavailable()
    evidence, case = evidence_in_case(db, user_id, job.evidence_id, permission, lock=lock)
    if lock:
        db.refresh(job, with_for_update=True)
    return job, evidence, case


@router.get("/integrity-checks/{checkId}", operation_id="getIntegrityCheck")
def integrity_check(checkId: UUID, request: Request, cookie: Cookie) -> IntegrityView:
    with authorized(request, cookie) as (db, _, user):
        job, _, _ = resolve_job(db, user.id, checkId, "INTEGRITY", "integrity.read")
        return job_view(db, job)


@router.get("/analysis-jobs/{jobId}", operation_id="getAnalysis")
def analysis_job(jobId: UUID, request: Request, cookie: Cookie) -> AnalysisView:
    with authorized(request, cookie) as (db, _, user):
        job, _, _ = resolve_job(db, user.id, jobId, "ANALYSIS", "analysis.read")
        return job_view(db, job)


@router.post("/analysis-jobs/{jobId}/cancellation", operation_id="cancelAnalysis")
def cancel_analysis(
    jobId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> AnalysisView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        job, evidence, case = resolve_job(db, user.id, jobId, "ANALYSIS", "analysis.run", lock=True)
        if job.requested_by != user.id:
            raise AuthError(403, "FORBIDDEN", "Only the requester can cancel this job")
        entry, replay = receipt(db, request, user.id, job.id, key, body)
        if replay:
            return command_result(entry, True, response, AnalysisView)
        if job.state not in ACTIVE:
            raise conflict()
        job.state, job.finished_at = "CANCELLED", datetime.now(UTC)
        job.fence = job.lease_until = None
        case_event(
            db,
            request,
            case.id,
            "ANALYSIS_CANCELLED",
            user.id,
            evidence_id=str(evidence.id),
            job_id=str(job.id),
        )
        return save_result(entry, job_view(db, job), response)


def claim_integrity(dep, job_id):
    with dep.sessions.begin() as db:
        job = db.get(OperationalJob, job_id, with_for_update=True)
        now = datetime.now(UTC)
        if (
            not job
            or job.kind != "INTEGRITY"
            or job.state not in ACTIVE
            or (job.lease_until is not None and job.lease_until > now)
        ):
            return None
        exhausted = job.attempts >= 4
        if not exhausted:
            job.attempts += 1
        job.state, job.fence = "RUNNING", uuid4()
        job.lease_until = job.available_at = now + timedelta(minutes=3)
        return job.fence, job.attempt_id, exhausted


def incident(db, evidence, attempt_id, code, now):
    existing = db.scalar(
        select(EvidenceIncident).where(
            EvidenceIncident.evidence_id == evidence.id,
            EvidenceIncident.closed_at.is_(None),
        )
    )
    if existing and existing.code == code:
        return
    if existing:
        existing.closed_at = now
        db.flush()
    db.add(EvidenceIncident(evidence_id=evidence.id, attempt_id=attempt_id, code=code))


def record_integrity(dep, job_id, fence, observation):
    with dep.sessions.begin() as db:
        job = db.get(OperationalJob, job_id)
        evidence = db.get(Evidence, job.evidence_id)
        review = db.scalar(select(QuarantineReview).where(QuarantineReview.job_id == job_id))
        user_ids = (job.requested_by, review.reviewer_id) if review else (job.requested_by,)
        db.scalars(
            select(User.id).where(User.id.in_(user_ids)).order_by(User.id).with_for_update()
        ).all()
        case = db.get(Case, evidence.case_id, with_for_update=True)
        db.refresh(evidence, with_for_update=True)
        db.refresh(job, with_for_update=True)
        now = datetime.now(UTC)
        if job.state != "RUNNING" or job.fence != fence or job.lease_until <= now:
            return
        job.lease_until = job.fence = None
        permitted = can_access(db, job.requested_by, "integrity.verify", case_id=case.id)
        if review:
            permitted = permitted and can_access(
                db, review.reviewer_id, "quarantine.review", case_id=case.id
            )
            permitted = (
                permitted
                and review.approver_id == job.requested_by
                and can_access(
                    db,
                    job.requested_by,
                    "quarantine.approve",
                    case_id=case.id,
                )
            )
        if not permitted:
            job.state, job.finished_at, job.failure_code = "CANCELLED", now, "ACCESS_REVOKED"
        elif observation is None and job.attempts < 4:
            job.state = "RETRY_WAIT"
            job.available_at = now + timedelta(seconds=5 * (2 ** (job.attempts - 1)))
            return
        else:
            obj = db.get(EvidenceObject, job.attempt_id)
            publication = db.get(Publication, evidence.id)
            published = publication is not None and publication.attempt_id == job.attempt_id
            job.state, job.finished_at = "COMPLETE", now
            if observation is None:
                job.outcome, job.failure_code = "UNAVAILABLE", "OBJECT_UNAVAILABLE"
                if published and evidence.state in {"AVAILABLE", "ARCHIVED"}:
                    evidence.state = "UNAVAILABLE"
                    incident(db, evidence, job.attempt_id, "OBJECT_UNAVAILABLE", now)
                    evidence.row_version += 1
            else:
                measured, size = observation
                job.observed_sha256, job.observed_size_bytes = measured, size
                job.outcome = (
                    "MATCH" if (measured, size) == (obj.sha256, obj.size_bytes) else "MISMATCH"
                )
                if job.outcome == "MISMATCH":
                    evidence.state = "QUARANTINED"
                    evidence.row_version += 1
                    incident(db, evidence, job.attempt_id, "INTEGRITY_MISMATCH", now)
                elif published and evidence.state == "QUARANTINED" and review:
                    cause = db.get(EvidenceIncident, review.incident_id)
                    if (
                        cause
                        and not cause.closed_at
                        and cause.evidence_id == evidence.id
                        and cause.attempt_id == obj.attempt_id
                    ):
                        cause.closed_at = now
                        evidence.state = "ARCHIVED" if case.state == "ARCHIVED" else "AVAILABLE"
                        evidence.row_version += 1
                elif published and evidence.state == "UNAVAILABLE":
                    evidence.state = "ARCHIVED" if case.state == "ARCHIVED" else "AVAILABLE"
                    evidence.row_version += 1
                    open_incident = db.scalar(
                        select(EvidenceIncident).where(
                            EvidenceIncident.evidence_id == evidence.id,
                            EvidenceIncident.closed_at.is_(None),
                        )
                    )
                    if open_incident:
                        open_incident.closed_at = now
        append(
            db,
            "CASE",
            case.id,
            "INTEGRITY_FINISHED",
            job.correlation_id,
            None,
            evidence_id=str(evidence.id),
            job_id=str(job.id),
            state=job.state,
            outcome=job.outcome,
        )


def verify_original(dep, settings, job_id):
    claimed = claim_integrity(dep, job_id)
    if claimed is None:
        return
    fence, attempt_id, exhausted = claimed
    observation = None
    if not exhausted:
        with dep.sessions() as db:
            obj = db.get(EvidenceObject, attempt_id)
            db.expunge(obj)
        if obj.storage_namespace == settings.minio_endpoint and obj.bucket == dep.buckets[0]:
            try:
                observation = measure_version(dep.storage, obj)
            except Exception:  # noqa: BLE001
                # A read failure is retried without exposing storage addresses or credentials.
                observation = None
    record_integrity(dep, job_id, fence, observation)


def due_integrity(dep):
    now = datetime.now(UTC)
    with dep.sessions.begin() as db:
        rows = db.scalars(
            select(OperationalJob)
            .where(
                OperationalJob.kind == "INTEGRITY",
                OperationalJob.state.in_(ACTIVE),
                OperationalJob.available_at <= now,
            )
            .order_by(OperationalJob.available_at, OperationalJob.id)
            .limit(20)
            .with_for_update(skip_locked=True)
        ).all()
        for job in rows:
            job.available_at = now + timedelta(seconds=20)
        return [job.id for job in rows]
