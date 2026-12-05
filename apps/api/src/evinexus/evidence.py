"""Evidence reservation, streaming acquisition and verified downloads."""

import asyncio
import hashlib
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryFile
from time import monotonic
from typing import Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from starlette.background import BackgroundTask
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse

from .auth import AuthError
from .ledger_core import case_event
from .models import Case
from .operations_models import CustodyHolder
from .preservation_models import (
    MAX_BYTES,
    Acquisition,
    AcquisitionFacts,
    Evidence,
    EvidenceIncident,
    EvidenceObject,
    Publication,
    ReadObservation,
    StreamFacts,
    VerificationDispatch,
)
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
    Version,
    authorized,
    command_result,
    conflict,
    paginate,
    receipt,
    require_version,
    scoped_case,
    unavailable,
)

router = APIRouter(prefix="/api/v1")
CHUNK = 1024 * 1024


@contextmanager
def evidence_spool(dep):
    if not dep.evidence_spool_slots.acquire(blocking=False):
        raise AuthError(503, "SERVICE_UNAVAILABLE", "Evidence staging capacity is busy", 5)
    try:
        with TemporaryFile() as file:
            yield file
    finally:
        dep.evidence_spool_slots.release()


EvidenceState = Literal[
    "PENDING", "INCOMPLETE", "AVAILABLE", "UNAVAILABLE", "QUARANTINED", "ARCHIVED"
]
AttemptState = Literal[
    "CREATED",
    "STREAMING",
    "VERIFYING",
    "COMPLETE",
    "INTERRUPTED",
    "FAILED_PERSISTENCE",
    "MISMATCH",
    "EXPIRED",
]


class RetryAcquisitionInput(Input):
    filename: str = Field(min_length=1, max_length=255)
    declared_source: str = Field(min_length=1, max_length=500)
    method: str = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, min_length=1, max_length=2000)
    declared_size_bytes: int = Field(ge=0, le=MAX_BYTES, strict=True)
    declared_sha256: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    declared_mime_type: str | None = Field(
        default=None, max_length=127, pattern=r"^[A-Za-z0-9!#$&^_.+-]+/[A-Za-z0-9!#$&^_.+-]+$"
    )

    @field_validator("declared_mime_type")
    @classmethod
    def normalize_mime(cls, value):
        return value.lower() if value else None

    @field_validator("filename")
    @classmethod
    def filename_only(cls, value):
        if value in {".", ".."} or any(c in "/\\" or ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("invalid filename")
        return value


class AcquisitionInput(RetryAcquisitionInput):
    label: str = Field(min_length=1, max_length=200)

    @field_validator("label")
    @classmethod
    def label_text(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("invalid label")
        return value


class AcquisitionView(BaseModel):
    id: UUID
    created_at: datetime
    evidence_id: UUID
    state: AttemptState
    expires_at: datetime
    review_deadline: datetime | None
    workflow_reason: Literal["CUSTODY_REVIEW", "RECONCILIATION_PENDING"] | None
    failure_code: str | None
    status_url: str
    actor_id: UUID
    filename: str
    declared_source: str
    method: str
    notes: str | None
    declared_size_bytes: int
    declared_sha256: str | None
    updated_at: datetime
    finished_at: datetime | None


class EvidenceView(BaseModel):
    id: UUID
    created_at: datetime
    version: int
    case_id: UUID
    label: str
    state: EvidenceState
    sha256: str | None
    size_bytes: int | None
    holder_id: UUID | None
    open_incident_id: UUID | None


def status_url(attempt_id):
    return f"/api/v1/acquisitions/{attempt_id}"


def attempt_view(facts, attempt):
    return AcquisitionView(
        id=attempt.id,
        created_at=facts.created_at,
        evidence_id=facts.evidence_id,
        state=attempt.state,
        expires_at=attempt.expires_at,
        review_deadline=attempt.review_deadline,
        workflow_reason="CUSTODY_REVIEW" if attempt.review_deadline else None,
        failure_code=attempt.failure_code,
        status_url=status_url(attempt.id),
        actor_id=facts.actor_id,
        filename=facts.filename,
        declared_source=facts.declared_source,
        method=facts.method,
        notes=facts.notes,
        declared_size_bytes=facts.declared_size_bytes,
        declared_sha256=facts.declared_sha256.hex() if facts.declared_sha256 else None,
        updated_at=attempt.updated_at,
        finished_at=attempt.finished_at,
    )


def evidence_projection(db, row):
    publication = db.get(Publication, row.id)
    obj = db.get(EvidenceObject, publication.attempt_id) if publication else None
    current_holder = db.get(CustodyHolder, row.id) if publication else None
    incident = db.scalar(
        select(EvidenceIncident.id).where(
            EvidenceIncident.evidence_id == row.id,
            EvidenceIncident.closed_at.is_(None),
        )
    )
    return evidence_view(row, publication, obj, current_holder, incident)


def evidence_view(row, publication, obj, current_holder, incident):
    return EvidenceView(
        id=row.id,
        created_at=row.created_at,
        version=row.row_version,
        case_id=row.case_id,
        label=row.label,
        state=row.state,
        holder_id=current_holder.user_id
        if current_holder
        else publication.accepted_by
        if publication
        else None,
        sha256=obj.sha256.hex() if obj else None,
        size_bytes=obj.size_bytes if obj else None,
        open_incident_id=incident,
    )


def evidence_page_projection(db, rows):
    if not rows:
        return []
    details = db.execute(
        select(Evidence.id, Publication, EvidenceObject, CustodyHolder, EvidenceIncident.id)
        .outerjoin(Publication, Publication.evidence_id == Evidence.id)
        .outerjoin(EvidenceObject, EvidenceObject.attempt_id == Publication.attempt_id)
        .outerjoin(CustodyHolder, CustodyHolder.evidence_id == Publication.evidence_id)
        .outerjoin(
            EvidenceIncident,
            (EvidenceIncident.evidence_id == Evidence.id) & EvidenceIncident.closed_at.is_(None),
        )
        .where(Evidence.id.in_([row.id for row in rows]))
    )
    by_id = {
        record_id: (publication, obj, holder, incident)
        for record_id, publication, obj, holder, incident in details
    }
    return [evidence_view(row, *by_id.get(row.id, (None, None, None, None))) for row in rows]


def mark_terminal(attempt, evidence, state, evidence_state, code, now):
    attempt.state = state
    attempt.failure_code = code
    attempt.updated_at = attempt.finished_at = now
    attempt.review_deadline = None
    evidence.row_version += 1
    evidence.state = evidence_state


def evidence_in_case(db, user_id, evidence_id, permission="evidence.read", *, lock=False):
    case_id = db.scalar(select(Evidence.case_id).where(Evidence.id == evidence_id))
    if case_id is None:
        raise unavailable()
    case = scoped_case(db, user_id, case_id, permission, lock=lock)
    row = db.get(Evidence, evidence_id, with_for_update=lock)
    return row, case


def get_attempt(db, user_id, attempt_id, permission="evidence.read", *, lock=False):
    evidence_id = db.scalar(select(Acquisition.evidence_id).where(Acquisition.id == attempt_id))
    if evidence_id is None:
        raise unavailable()
    evidence, case = evidence_in_case(db, user_id, evidence_id, permission, lock=lock)
    return (
        db.get(Acquisition, attempt_id, with_for_update=lock),
        db.get(AcquisitionFacts, attempt_id),
        evidence,
        case,
    )


def reserve(db, dep, active, user, evidence, body):
    now = datetime.now(UTC)
    count = db.scalar(
        select(func.count())
        .select_from(Acquisition)
        .join(
            AcquisitionFacts,
            AcquisitionFacts.id == Acquisition.id,
        )
        .where(
            AcquisitionFacts.actor_id == user.id,
            Acquisition.state.in_(("CREATED", "STREAMING")),
            Acquisition.expires_at > now,
        )
    )
    if count >= 2:
        raise AuthError(429, "UPLOAD_LIMIT_REACHED", "Too many active upload reservations", 60)
    values = body.model_dump(exclude={"label", "declared_sha256"})
    attempt_id = uuid4()
    facts = AcquisitionFacts(
        id=attempt_id,
        evidence_id=evidence.id,
        actor_id=user.id,
        session_id=active.id,
        declared_sha256=bytes.fromhex(body.declared_sha256) if body.declared_sha256 else None,
        **values,
    )
    db.add(facts)
    db.flush()
    row = Acquisition(
        id=attempt_id,
        evidence_id=evidence.id,
        case_id=evidence.case_id,
        bucket=dep.buckets[0],
        object_key=f"originals/{attempt_id.hex}",
        expires_at=now + timedelta(minutes=30),
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return attempt_view(facts, row)


def acquisition_receipt(entry, view, response):
    response.headers["Location"] = view.status_url
    entry.response = {
        "body": view.model_dump(mode="json"),
        "headers": {"Location": view.status_url},
    }
    return view


@router.get("/cases/{caseId}/evidence", operation_id="listEvidence")
def evidence_list(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: EvidenceState | None = None,
) -> Page[EvidenceView]:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId, "evidence.read")
        query = select(Evidence).where(Evidence.case_id == caseId)
        if state:
            query = query.where(Evidence.state == state)
        return paginate(
            db,
            request,
            query,
            user.id,
            EvidenceView,
            (Evidence.created_at, Evidence.id),
            limit,
            cursor,
            sort,
            state,
            project_page=lambda rows: evidence_page_projection(db, rows),
        )


@router.get("/evidence/{evidenceId}", operation_id="getEvidence")
def evidence_detail(
    evidenceId: UUID, request: Request, response: Response, cookie: Cookie
) -> EvidenceView:
    with authorized(request, cookie) as (db, _, user):
        row, _ = evidence_in_case(db, user.id, evidenceId)
        response.headers["ETag"] = f'"{row.row_version}"'
        return evidence_projection(db, row)


@router.get("/acquisitions/{attemptId}", operation_id="getAcquisition")
def acquisition(attemptId: UUID, request: Request, cookie: Cookie) -> AcquisitionView:
    with authorized(request, cookie) as (db, _, user):
        attempt, facts, _, _ = get_attempt(db, user.id, attemptId)
        return attempt_view(facts, attempt)


@router.post("/cases/{caseId}/acquisitions", status_code=201, operation_id="createAcquisition")
def create_acquisition(
    caseId: UUID,
    body: AcquisitionInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> AcquisitionView:
    with authorized(request, cookie, csrf, mutation=True) as (db, active, user):
        case = scoped_case(db, user.id, caseId, "evidence.acquire", lock=True)
        entry, replay = receipt(db, request, user.id, caseId, key, body)
        if replay:
            return command_result(entry, True, response, AcquisitionView)
        if case.state != "OPEN":
            raise conflict()
        evidence = Evidence(case_id=caseId, created_by=user.id, label=body.label)
        db.add(evidence)
        db.flush()
        view = reserve(db, request.app.state.dependencies, active, user, evidence, body)
        case_event(
            db,
            request,
            case.id,
            "ACQUISITION_RESERVED",
            user.id,
            evidence_id=str(evidence.id),
            attempt_id=str(view.id),
        )
        return acquisition_receipt(entry, view, response)


@router.post(
    "/evidence/{evidenceId}/acquisitions", status_code=201, operation_id="retryAcquisition"
)
def retry_acquisition(
    evidenceId: UUID,
    body: RetryAcquisitionInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> AcquisitionView:
    with authorized(request, cookie, csrf, mutation=True) as (db, active, user):
        row, case = evidence_in_case(db, user.id, evidenceId, "evidence.acquire", lock=True)
        entry, replay = receipt(db, request, user.id, row.id, key, body, version)
        if replay:
            return command_result(entry, True, response, AcquisitionView)
        require_version(row, version)
        if row.state != "INCOMPLETE" or case.state != "OPEN":
            raise conflict()
        row.state = "PENDING"
        row.row_version += 1
        view = reserve(db, request.app.state.dependencies, active, user, row, body)
        case_event(
            db,
            request,
            case.id,
            "ACQUISITION_RETRIED",
            user.id,
            evidence_id=str(row.id),
            attempt_id=str(view.id),
        )
        return acquisition_receipt(entry, view, response)


@dataclass(frozen=True)
class UploadClaim:
    bucket: str
    key: str
    expected_size: int
    expires_at: datetime


def claim_upload(request, cookie, csrf, attempt_id, content_length):
    with authorized(request, cookie, csrf, mutation=True) as (db, active, user):
        attempt, facts, _, case = get_attempt(
            db, user.id, attempt_id, "evidence.acquire", lock=True
        )
        if facts.actor_id != user.id or facts.session_id != active.id:
            raise unavailable()
        now = datetime.now(UTC)
        if case.state != "OPEN" or attempt.state != "CREATED" or attempt.expires_at <= now:
            raise conflict()
        if content_length is not None and content_length != facts.declared_size_bytes:
            raise AuthError(400, "INVALID_REQUEST", "Content length differs from the reservation")
        attempt.state, attempt.updated_at = "STREAMING", now
        return UploadClaim(
            attempt.bucket, attempt.object_key, facts.declared_size_bytes, attempt.expires_at
        )


def save_stream(request, cookie, csrf, attempt_id, measured, digest_bytes):
    with authorized(request, cookie, csrf, mutation=True) as (db, active, user):
        attempt, facts, _, case = get_attempt(
            db, user.id, attempt_id, "evidence.acquire", lock=True
        )
        now = datetime.now(UTC)
        if (
            facts.session_id != active.id
            or attempt.state != "STREAMING"
            or case.state != "OPEN"
            or attempt.expires_at <= now
        ):
            raise conflict()
        db.add(
            StreamFacts(
                attempt_id=attempt_id, size_bytes=measured, sha256=digest_bytes, finished_at=now
            )
        )
        case_event(
            db,
            request,
            case.id,
            "ACQUISITION_SEALED",
            user.id,
            evidence_id=str(attempt.evidence_id),
            attempt_id=str(attempt_id),
            size_bytes=measured,
        )


def finish_upload(request, attempt_id, version_id):
    # The sealed stream and immutable reservation identify the only admitted upload.
    with request.app.state.dependencies.sessions.begin() as db:
        case_id, evidence_id = db.execute(
            select(Acquisition.case_id, Acquisition.evidence_id).where(
                Acquisition.id == attempt_id,
            )
        ).one()
        db.get(Case, case_id, with_for_update=True)
        db.get(Evidence, evidence_id, with_for_update=True)
        attempt = db.get(Acquisition, attempt_id, with_for_update=True)
        facts = db.get(AcquisitionFacts, attempt_id)
        stream = db.get(StreamFacts, attempt_id)
        if attempt.state != "STREAMING" or stream is None:
            raise conflict()
        now = datetime.now(UTC)
        if version_id:
            db.add(
                pinned_object(
                    request.app.state.settings.minio_endpoint, attempt, stream, version_id
                )
            )
        attempt.state, attempt.updated_at = "VERIFYING", now
        db.add(VerificationDispatch(attempt_id=attempt_id, available_at=now))
        return attempt_view(facts, attempt)


def pinned_object(namespace, attempt, stream, version_id):
    return EvidenceObject(
        attempt_id=attempt.id,
        evidence_id=attempt.evidence_id,
        storage_namespace=namespace,
        bucket=attempt.bucket,
        object_key=attempt.object_key,
        version_id=version_id,
        sha256=stream.sha256,
        size_bytes=stream.size_bytes,
    )


def stop_unsealed(request, attempt_id):
    with request.app.state.dependencies.sessions.begin() as db:
        case_id, evidence_id = db.execute(
            select(Acquisition.case_id, Acquisition.evidence_id).where(
                Acquisition.id == attempt_id,
            )
        ).one()
        db.get(Case, case_id, with_for_update=True)
        evidence = db.get(Evidence, evidence_id, with_for_update=True)
        attempt = db.get(Acquisition, attempt_id, with_for_update=True)
        if attempt.state == "STREAMING" and db.get(StreamFacts, attempt_id) is None:
            mark_terminal(
                attempt,
                evidence,
                "INTERRUPTED",
                "INCOMPLETE",
                "UPLOAD_INTERRUPTED",
                datetime.now(UTC),
            )


def content_headers(request):
    if request.headers.getlist("content-type") != ["application/octet-stream"]:
        raise AuthError(415, "UNSUPPORTED_MEDIA_TYPE", "Expected application/octet-stream")
    if any(name in request.headers for name in ("content-encoding", "range", "content-range")):
        raise AuthError(400, "INVALID_REQUEST", "Encoded or partial uploads are unavailable")
    lengths = request.headers.getlist("content-length")
    if not lengths:
        return None
    if (
        len(lengths) != 1
        or not lengths[0].isascii()
        or not lengths[0].isdecimal()
        or len(lengths[0]) > 10
    ):
        raise AuthError(400, "INVALID_REQUEST", "Invalid content length")
    length = int(lengths[0])
    if length > MAX_BYTES:
        raise AuthError(413, "UPLOAD_TOO_LARGE", "Upload exceeds maximum size")
    return length


@router.put(
    "/acquisitions/{attemptId}/content",
    status_code=202,
    operation_id="uploadAcquisition",
    openapi_extra={
        "parameters": [
            {
                "name": "Content-Length",
                "in": "header",
                "required": False,
                "schema": {"type": "integer", "minimum": 0, "maximum": MAX_BYTES},
            }
        ],
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        },
    },
)
async def upload(
    attemptId: UUID, request: Request, response: Response, cookie: Cookie, csrf: CSRF
) -> AcquisitionView:
    length = content_headers(request)
    claim = None
    dep = request.app.state.dependencies
    storage = dep.storage
    measured = 0
    digest = hashlib.sha256()
    try:
        with evidence_spool(dep) as file:
            claim = await run_in_threadpool(claim_upload, request, cookie, csrf, attemptId, length)
            async with asyncio.timeout(
                max(0, (claim.expires_at - datetime.now(UTC)).total_seconds())
            ):
                async for chunk in request.stream():
                    measured += len(chunk)
                    if measured > claim.expected_size:
                        raise AuthError(413, "UPLOAD_TOO_LARGE", "Upload exceeds declared length")
                    digest.update(chunk)
                    await run_in_threadpool(file.write, chunk)
            if measured != claim.expected_size:
                raise AuthError(400, "INVALID_REQUEST", "Upload ended before declared length")
            try:
                bucket_versioning = await run_in_threadpool(
                    storage.get_bucket_versioning, claim.bucket
                )
                if bucket_versioning.status != "Enabled":
                    raise RuntimeError
            except Exception:  # noqa: BLE001
                raise AuthError(
                    503, "STORAGE_UNAVAILABLE", "Versioned evidence storage unavailable"
                ) from None
            await run_in_threadpool(
                save_stream, request, cookie, csrf, attemptId, measured, digest.digest()
            )
            file.seek(0)
            try:
                result = await run_in_threadpool(
                    storage.put_object,
                    claim.bucket,
                    claim.key,
                    file,
                    measured,
                    part_size=5 * CHUNK,
                    num_parallel_uploads=1,
                    content_type="application/octet-stream",
                )
            except Exception:  # noqa: BLE001
                # A timeout may follow a successful object write. Reconcile the sealed attempt.
                result = None
            version_id = result.version_id if result and result.version_id != "null" else None
            view = await run_in_threadpool(finish_upload, request, attemptId, version_id)
    except (AuthError, ClientDisconnect, TimeoutError, OSError) as error:
        if claim is not None:
            await run_in_threadpool(stop_unsealed, request, attemptId)
        if isinstance(error, AuthError):
            raise
        raise AuthError(400, "INVALID_REQUEST", "Upload interrupted") from None
    response.headers["Location"] = view.status_url
    return view


def measure_version(storage, obj, file=None):
    body = storage.get_object(obj.bucket, obj.object_key, version_id=obj.version_id)
    digest = hashlib.sha256()
    size = 0
    deadline = monotonic() + 120
    try:
        for chunk in body.stream(CHUNK):
            if monotonic() > deadline:
                raise TimeoutError("Evidence read deadline exceeded")
            size += len(chunk)
            if size > obj.size_bytes:
                return None, None
            digest.update(chunk)
            if file is not None:
                file.write(chunk)
        return digest.digest(), size
    finally:
        body.close()
        body.release_conn()


def read_version(storage, obj, file=None):
    return measure_version(storage, obj, file) == (obj.sha256, obj.size_bytes)


def attachment(file, cleanup, filename, size):
    def stream():
        try:
            while chunk := file.read(CHUNK):
                yield chunk
        finally:
            cleanup()

    return StreamingResponse(
        stream(),
        media_type="application/octet-stream",
        background=BackgroundTask(cleanup),
        headers={
            "Content-Length": str(size),
            "Content-Disposition": f"attachment; filename=\"evidence.bin\"; filename*=UTF-8''{quote(filename, safe='')}",
        },
    )


@router.post(
    "/evidence/{evidenceId}/downloads",
    operation_id="downloadEvidence",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def download(evidenceId: UUID, request: Request, cookie: Cookie, csrf: CSRF):
    if "range" in request.headers:
        raise AuthError(400, "INVALID_REQUEST", "Partial downloads are unavailable")
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        evidence, _ = evidence_in_case(db, user.id, evidenceId, "evidence.download")
        selected = db.get(Publication, evidence.id)
        if evidence.state == "UNAVAILABLE":
            raise AuthError(503, "STORAGE_UNAVAILABLE", "Evidence is unavailable")
        if evidence.state not in {"AVAILABLE", "ARCHIVED"} or selected is None:
            raise conflict()
        obj = db.get(EvidenceObject, selected.attempt_id)
        if obj is None or obj.storage_namespace != request.app.state.settings.minio_endpoint:
            raise AuthError(503, "STORAGE_UNAVAILABLE", "Evidence is unavailable")
        filename = db.get(AcquisitionFacts, selected.attempt_id).filename
    spool = ExitStack()
    try:
        file = spool.enter_context(evidence_spool(request.app.state.dependencies))
        try:
            verified = read_version(request.app.state.dependencies.storage, obj, file)
            outcome = "MATCH" if verified else "MISMATCH"
        except Exception:  # noqa: BLE001
            outcome = "UNAVAILABLE"
        with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
            current, _ = evidence_in_case(db, user.id, evidenceId, "evidence.download", lock=True)
            publication = db.get(Publication, evidenceId)
            if (
                current.state not in {"AVAILABLE", "ARCHIVED"}
                or publication.attempt_id != obj.attempt_id
            ):
                raise conflict()
            db.add(
                ReadObservation(
                    attempt_id=obj.attempt_id,
                    actor_id=user.id,
                    outcome=outcome,
                    correlation_id=request.state.correlation_id,
                )
            )
            case_event(
                db,
                request,
                current.case_id,
                "ORIGINAL_DOWNLOAD_CHECKED",
                user.id,
                evidence_id=str(evidenceId),
                outcome=outcome,
            )
            if outcome != "MATCH":
                current.state = "QUARANTINED" if outcome == "MISMATCH" else "UNAVAILABLE"
                current.row_version += 1
                db.add(
                    EvidenceIncident(
                        evidence_id=evidenceId, attempt_id=obj.attempt_id, code=outcome
                    )
                )
        if outcome == "MISMATCH":
            raise AuthError(409, "INTEGRITY_MISMATCH", "Recorded evidence digest did not match")
        if outcome == "UNAVAILABLE":
            raise AuthError(503, "STORAGE_UNAVAILABLE", "Evidence is unavailable")
        file.seek(0)
        return attachment(file, spool.close, filename, obj.size_bytes)
    except BaseException:
        spool.close()
        raise


@router.post(
    "/acquisitions/{attemptId}/custody-acceptance",
    status_code=202,
    operation_id="acceptAcquisitionCustody",
)
def accept_custody(
    attemptId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> AcquisitionView:
    with authorized(request, cookie, csrf, mutation=True) as (db, active, user):
        attempt, facts, _, case = get_attempt(db, user.id, attemptId, "evidence.acquire", lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body)
        if replay:
            return command_result(entry, True, response, AcquisitionView)
        now = datetime.now(UTC)
        if (
            case.state != "OPEN"
            or attempt.state != "VERIFYING"
            or attempt.review_deadline is None
            or attempt.review_deadline <= now
            or attempt.accepted_by
            or facts.actor_id == user.id
        ):
            raise conflict()
        attempt.accepted_by = user.id
        attempt.accepting_session_id = active.id
        attempt.acceptance_reason = body.reason
        attempt.updated_at = now
        job = db.get(VerificationDispatch, attemptId, with_for_update=True)
        job.available_at, job.finished_at = now, None
        job.attempt_count = 0
        job.lease_until = job.worker_token = None
        case_event(
            db,
            request,
            case.id,
            "ACQUISITION_CUSTODY_ACCEPTANCE",
            user.id,
            evidence_id=str(attempt.evidence_id),
            attempt_id=str(attemptId),
        )
        return acquisition_receipt(entry, attempt_view(facts, attempt), response)
