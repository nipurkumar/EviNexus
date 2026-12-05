"""Authorized read surfaces for verified parser output and duplicate candidates."""

from contextlib import ExitStack
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from starlette.responses import StreamingResponse

from .auth import AuthError
from .evidence import (
    EvidenceView,
    attachment,
    evidence_in_case,
    evidence_projection,
    evidence_spool,
    read_version,
)
from .jobs import resolve_job
from .ledger_core import case_event
from .operations_models import DerivedArtifact, Finding, OperationalJob
from .preservation_models import Evidence, EvidenceObject, Publication, duplicate_candidates
from .workspace import (
    CSRF,
    Cookie,
    Cursor,
    Limit,
    Order,
    Page,
    authorized,
    conflict,
    paginate,
    unavailable,
)

router = APIRouter(prefix="/api/v1")


class FindingField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    value: str = Field(min_length=1, max_length=1000)


class FindingView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    kind: Literal[
        "signature",
        "mime",
        "exif",
        "pdf_metadata",
        "duplicate",
        "image_metadata",
        "office_metadata",
    ]
    schema_version: int
    fields: list[FindingField] = Field(max_length=64)


class ArtifactView(BaseModel):
    id: UUID
    created_at: datetime
    job_id: UUID
    sha256: str
    size_bytes: int
    media_type: str
    input_sha256: str
    tool: str
    tool_version: str


def findings_query(evidence_id):
    return (
        select(Finding)
        .join(OperationalJob, OperationalJob.id == Finding.job_id)
        .where(
            OperationalJob.evidence_id == evidence_id,
            OperationalJob.kind == "ANALYSIS",
            OperationalJob.state == "SUCCEEDED",
        )
    )


@router.get("/analysis-jobs/{jobId}/findings", operation_id="listFindings")
def findings(
    jobId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[FindingView]:
    with authorized(request, cookie) as (db, _, user):
        job, evidence, _ = resolve_job(db, user.id, jobId, "ANALYSIS", "analysis.read")
        if job.state != "SUCCEEDED":
            return Page[FindingView](items=[], next_cursor=None)
        query = findings_query(evidence.id).where(Finding.job_id == job.id)
        return paginate(
            db,
            request,
            query,
            user.id,
            FindingView,
            (Finding.ordinal, Finding.id),
            limit,
            cursor,
            sort,
            None,
        )


@router.get("/analysis-jobs/{jobId}/derived-artifacts", operation_id="listDerivedArtifacts")
def artifacts(
    jobId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[ArtifactView]:
    with authorized(request, cookie) as (db, _, user):
        job, evidence, _ = resolve_job(db, user.id, jobId, "ANALYSIS", "analysis.read")
        if job.state != "SUCCEEDED" or evidence.state not in {"AVAILABLE", "ARCHIVED"}:
            return Page[ArtifactView](items=[], next_cursor=None)
        original = db.get(EvidenceObject, job.attempt_id)

        def project(row):
            return ArtifactView(
                id=row.id,
                created_at=row.created_at,
                job_id=row.job_id,
                sha256=row.sha256.hex(),
                size_bytes=row.size_bytes,
                media_type=row.media_type,
                input_sha256=original.sha256.hex(),
                tool=row.tool,
                tool_version=row.tool_version,
            )

        query = select(DerivedArtifact).where(DerivedArtifact.job_id == jobId)
        return paginate(
            db,
            request,
            query,
            user.id,
            ArtifactView,
            (DerivedArtifact.created_at, DerivedArtifact.id),
            limit,
            cursor,
            sort,
            None,
            project=project,
        )


def resolve_artifact(db, user, artifact_id, *, lock=False):
    row = db.get(DerivedArtifact, artifact_id)
    if not row:
        raise unavailable()
    job, evidence, case = resolve_job(
        db, user.id, row.job_id, "ANALYSIS", "analysis.read", lock=lock
    )
    if job.state != "SUCCEEDED" or evidence.state not in {"AVAILABLE", "ARCHIVED"}:
        raise conflict()
    return row, evidence, case


@router.post(
    "/derived-artifacts/{artifactId}/downloads",
    operation_id="downloadDerivedArtifact",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def download_artifact(artifactId: UUID, request: Request, cookie: Cookie, csrf: CSRF):
    if "range" in request.headers:
        raise AuthError(400, "INVALID_REQUEST", "Partial downloads are unavailable")
    dep = request.app.state.dependencies
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        original, _, _ = resolve_artifact(db, user, artifactId)
        if (
            original.bucket != dep.buckets[1]
            or original.storage_namespace != request.app.state.settings.minio_endpoint
        ):
            raise AuthError(503, "STORAGE_UNAVAILABLE", "Artifact is unavailable")
    spool = ExitStack()
    try:
        file = spool.enter_context(evidence_spool(dep))
        try:
            outcome = "MATCH" if read_version(dep.storage, original, file) else "MISMATCH"
        except Exception:  # noqa: BLE001
            outcome = "UNAVAILABLE"
        with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
            _, evidence, case = resolve_artifact(db, user, artifactId, lock=True)
            case_event(
                db,
                request,
                case.id,
                "DERIVED_DOWNLOAD_CHECKED",
                user.id,
                artifact_id=str(artifactId),
                evidence_id=str(evidence.id),
                outcome=outcome,
            )
        if outcome == "UNAVAILABLE":
            raise AuthError(503, "STORAGE_UNAVAILABLE", "Artifact is unavailable")
        if outcome == "MISMATCH":
            raise AuthError(409, "INTEGRITY_MISMATCH", "Artifact integrity did not match")
        file.seek(0)
        return attachment(file, spool.close, "derived-artifact.bin", original.size_bytes)
    except BaseException:
        spool.close()
        raise


@router.get("/evidence/{evidenceId}/duplicates", operation_id="listDuplicates")
def duplicates(
    evidenceId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[EvidenceView]:
    with authorized(request, cookie) as (db, _, user):
        original, case = evidence_in_case(db, user.id, evidenceId, "evidence.read")
        publication = db.get(Publication, original.id)
        if not publication or original.state not in {"AVAILABLE", "ARCHIVED"}:
            return Page[EvidenceView](items=[], next_cursor=None)
        source = db.get(EvidenceObject, publication.attempt_id)
        query = duplicate_candidates(original.id, case.id, source.sha256, source.size_bytes)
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
            None,
            project=lambda row: evidence_projection(db, row),
        )
