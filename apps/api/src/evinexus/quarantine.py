"""Independent quarantine review followed by a fresh pinned-byte check."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict

from .auth import FRESH, AuthError
from .authorization import can_access
from .evidence import evidence_in_case
from .jobs import IntegrityView, job_view, queue, save_result
from .ledger_core import case_event
from .operations_models import QuarantineReview
from .preservation_models import EvidenceIncident, Publication
from .workspace import (
    CSRF,
    Cookie,
    Key,
    Reason,
    authorized,
    command_result,
    conflict,
    receipt,
    unavailable,
)

router = APIRouter(prefix="/api/v1")


class ReviewView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    incident_id: UUID
    reviewer_id: UUID
    approved_at: datetime | None
    reason: str


def ensure_reviewable(db, evidence, incident):
    if not incident or incident.evidence_id != evidence.id:
        raise unavailable()
    publication = db.get(Publication, evidence.id)
    if (
        not publication
        or incident.closed_at
        or evidence.state != "QUARANTINED"
        or (publication.attempt_id != incident.attempt_id)
    ):
        raise conflict()
    return publication


@router.post(
    "/evidence/{evidenceId}/incidents/{incidentId}/reviews",
    status_code=201,
    operation_id="reviewQuarantine",
)
def review(
    evidenceId: UUID,
    incidentId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> ReviewView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        evidence, case = evidence_in_case(db, user.id, evidenceId, "quarantine.review", lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body)
        if replay:
            return command_result(entry, True, response, ReviewView)
        ensure_reviewable(db, evidence, db.get(EvidenceIncident, incidentId))
        row = QuarantineReview(incident_id=incidentId, reviewer_id=user.id, reason=body.reason)
        db.add(row)
        db.flush()
        case_event(
            db,
            request,
            case.id,
            "QUARANTINE_REVIEWED",
            user.id,
            evidence_id=str(evidence.id),
            review_id=str(row.id),
        )
        return save_result(entry, ReviewView.model_validate(row), response)


def reviewer(db, review_id):
    row = db.get(QuarantineReview, review_id)
    return row.reviewer_id if row else None


@router.post(
    "/quarantine-reviews/{reviewId}/approval", status_code=202, operation_id="approveQuarantine"
)
def approve(
    reviewId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> IntegrityView:
    with authorized(
        request, cookie, csrf, mutation=True, also_lock=lambda db: reviewer(db, reviewId)
    ) as (db, session, user):
        row = db.get(QuarantineReview, reviewId)
        cause = db.get(EvidenceIncident, row.incident_id) if row else None
        if not cause:
            raise unavailable()
        evidence, case = evidence_in_case(
            db, user.id, cause.evidence_id, "quarantine.approve", lock=True
        )
        db.refresh(row)
        entry, replay = receipt(db, request, user.id, case.id, key, body)
        if replay:
            return command_result(entry, True, response, IntegrityView)
        now = datetime.now(UTC)
        if now - session.authenticated_at >= FRESH:
            raise AuthError(403, "FRESH_AUTH_REQUIRED", "Fresh authentication required")
        if row.reviewer_id == user.id or not can_access(
            db, row.reviewer_id, "quarantine.review", case_id=case.id
        ):
            raise AuthError(403, "FORBIDDEN", "Independent review required")
        if row.approved_at:
            raise conflict()
        publication = ensure_reviewable(db, evidence, cause)
        job = queue(
            db, evidence, publication.attempt_id, user.id, request.state.correlation_id, "INTEGRITY"
        )
        row.approver_id, row.approved_at, row.job_id = user.id, now, job.id
        case_event(
            db,
            request,
            case.id,
            "QUARANTINE_APPROVED",
            user.id,
            evidence_id=str(evidence.id),
            review_id=str(row.id),
            reason=body.reason,
        )
        return save_result(entry, job_view(db, job), response, f"/api/v1/integrity-checks/{job.id}")
