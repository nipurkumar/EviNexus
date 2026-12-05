"""Secure retention policy assignment, legal holds and controlled archival."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text

from .administration import require_admin
from .auth import FRESH, AuthError
from .authorization import can_access
from .jobs import save_result
from .ledger_core import case_event, system_event
from .operations_models import ArchiveApproval, CaseHold, CaseRetention, RetentionPolicy
from .preservation_models import Evidence, EvidenceIncident
from .workspace import (
    CSRF,
    CaseView,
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
    updated,
)

router = APIRouter(prefix="/api/v1")


class PolicyInput(Input):
    code: str = Field(min_length=1, max_length=64)
    review_interval_days: int = Field(ge=1, le=36500, strict=True)
    description: str = Field(min_length=1, max_length=1000)


class PolicyView(PolicyInput):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    revision: int


class RetentionInput(Reason):
    policy_id: UUID
    review_at: AwareDatetime


class RetentionView(BaseModel):
    case_id: UUID
    policy_id: UUID
    review_at: datetime
    version: int


class HoldView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime
    case_id: UUID
    reason: str
    released_at: datetime | None


class ArchiveApprovalInput(Reason):
    incident_id: UUID


def retention_reader(db, user, case_id):
    permission = (
        "retention.manage"
        if can_access(db, user.id, "retention.manage", case_id=case_id)
        else "retention.read"
    )
    return scoped_case(db, user.id, case_id, permission)


def retention_view(case, row, response):
    response.headers["ETag"] = f'"{case.row_version}"'
    return RetentionView(
        case_id=case.id, policy_id=row.policy_id, review_at=row.review_at, version=case.row_version
    )


@router.get("/retention-policies", operation_id="listRetentionPolicies")
def policies(
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[PolicyView]:
    with authorized(request, cookie) as (db, _, user):
        return paginate(
            db,
            request,
            select(RetentionPolicy),
            user.id,
            PolicyView,
            (RetentionPolicy.created_at, RetentionPolicy.id),
            limit,
            cursor,
            sort,
            None,
        )


@router.post("/admin/retention-policies", status_code=201, operation_id="createPolicyRevision")
def create_policy(
    body: PolicyInput, request: Request, response: Response, cookie: Cookie, csrf: CSRF, key: Key
) -> PolicyView:
    with authorized(request, cookie, csrf, mutation=True) as (db, session, user):
        require_admin(db, user, session, "settings.manage")
        entry, replay = receipt(db, request, user.id, user.id, key, body)
        if replay:
            return command_result(entry, True, response, PolicyView)
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:code), 4404)"), {"code": body.code})
        number = db.scalar(
            select(func.max(RetentionPolicy.revision)).where(RetentionPolicy.code == body.code)
        )
        row = RetentionPolicy(**body.model_dump(), revision=(number or 0) + 1)
        db.add(row)
        db.flush()
        system_event(
            db,
            request,
            "RETENTION_POLICY_CREATED",
            user.id,
            policy_id=str(row.id),
            revision=row.revision,
        )
        return save_result(
            entry, PolicyView.model_validate(row), response, "/api/v1/retention-policies"
        )


@router.get("/cases/{caseId}/retention", operation_id="getRetention")
def get_retention(
    caseId: UUID, request: Request, response: Response, cookie: Cookie
) -> RetentionView:
    with authorized(request, cookie) as (db, _, user):
        case = retention_reader(db, user, caseId)
        row = db.get(CaseRetention, case.id)
        if not row:
            raise unavailable()
        return retention_view(case, row, response)


@router.put("/cases/{caseId}/retention", operation_id="setRetention")
def set_retention(
    caseId: UUID,
    body: RetentionInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> RetentionView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case = scoped_case(db, user.id, caseId, "retention.manage", lock=True)
        require_version(case, version)
        if db.get(RetentionPolicy, body.policy_id) is None:
            raise unavailable()
        row = db.get(CaseRetention, case.id)
        if row:
            row.policy_id, row.review_at = body.policy_id, body.review_at
            row.row_version += 1
        else:
            row = CaseRetention(case_id=case.id, policy_id=body.policy_id, review_at=body.review_at)
            db.add(row)
        updated(case)
        case_event(
            db,
            request,
            case.id,
            "RETENTION_ASSIGNED",
            user.id,
            policy_id=str(body.policy_id),
            review_at=body.review_at.isoformat(),
            reason=body.reason,
        )
        return retention_view(case, row, response)


@router.get("/cases/{caseId}/holds", operation_id="listHolds")
def holds(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[HoldView]:
    with authorized(request, cookie) as (db, _, user):
        retention_reader(db, user, caseId)
        return paginate(
            db,
            request,
            select(CaseHold).where(CaseHold.case_id == caseId),
            user.id,
            HoldView,
            (CaseHold.created_at, CaseHold.id),
            limit,
            cursor,
            sort,
            None,
        )


@router.post("/cases/{caseId}/holds", status_code=201, operation_id="placeHold")
def place_hold(
    caseId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> HoldView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case = scoped_case(db, user.id, caseId, "retention.manage", lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body)
        if replay:
            return command_result(entry, True, response, HoldView)
        row = CaseHold(case_id=case.id, reason=body.reason)
        db.add(row)
        db.flush()
        updated(case)
        case_event(
            db, request, case.id, "HOLD_PLACED", user.id, hold_id=str(row.id), reason=body.reason
        )
        return save_result(
            entry, HoldView.model_validate(row), response, f"/api/v1/cases/{case.id}/holds"
        )


@router.post("/cases/{caseId}/holds/{holdId}/release", operation_id="releaseHold")
def release_hold(
    caseId: UUID,
    holdId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> HoldView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case = scoped_case(db, user.id, caseId, "retention.manage", lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body)
        if replay:
            return command_result(entry, True, response, HoldView)
        row = db.get(CaseHold, holdId)
        if not row or row.case_id != case.id:
            raise unavailable()
        if row.released_at:
            raise conflict()
        row.released_at = datetime.now(UTC)
        updated(case)
        case_event(
            db, request, case.id, "HOLD_RELEASED", user.id, hold_id=str(row.id), reason=body.reason
        )
        return save_result(entry, HoldView.model_validate(row), response)


@router.post(
    "/cases/{caseId}/archive-approvals", status_code=204, operation_id="approveArchiveIncident"
)
def approve_archive(
    caseId: UUID,
    body: ArchiveApprovalInput,
    request: Request,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> None:
    with authorized(request, cookie, csrf, mutation=True) as (db, session, user):
        case = scoped_case(db, user.id, caseId, "case.archive.approve", lock=True)
        if datetime.now(UTC) - session.authenticated_at >= FRESH:
            raise AuthError(403, "FRESH_AUTH_REQUIRED", "Fresh authentication required")
        require_version(case, version)
        row = db.get(EvidenceIncident, body.incident_id)
        evidence = db.get(Evidence, row.evidence_id) if row else None
        if not evidence or evidence.case_id != case.id:
            raise unavailable()
        if case.state != "CLOSED" or row.closed_at:
            raise conflict()
        if not db.get(ArchiveApproval, (row.id, case.row_version)):
            db.add(
                ArchiveApproval(
                    incident_id=row.id,
                    case_version=case.row_version,
                    auditor_id=user.id,
                    occurred_at=datetime.now(UTC),
                )
            )
            case_event(
                db,
                request,
                case.id,
                "ARCHIVE_INCIDENT_APPROVED",
                user.id,
                reason=body.reason,
                incident_id=str(row.id),
                version=case.row_version,
            )


def archived_incidents(db, case_id):
    return db.scalars(
        select(EvidenceIncident)
        .join(Evidence, Evidence.id == EvidenceIncident.evidence_id)
        .where(
            Evidence.case_id == case_id,
            EvidenceIncident.closed_at.is_(None),
        )
    ).all()


@router.post("/cases/{caseId}/archival", operation_id="archiveCase")
def archive(
    caseId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> CaseView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case = scoped_case(db, user.id, caseId, "case.archive.request", lock=True)
        entry, replay = receipt(db, request, user.id, case.id, key, body, version)
        if replay:
            return command_result(entry, True, response, CaseView)
        require_version(case, version)
        if case.state != "CLOSED":
            raise conflict()
        for row in archived_incidents(db, case.id):
            approval = db.get(ArchiveApproval, (row.id, case.row_version))
            if (
                not approval
                or approval.auditor_id == user.id
                or not can_access(
                    db,
                    approval.auditor_id,
                    "case.archive.approve",
                    case_id=case.id,
                )
            ):
                raise AuthError(
                    409, "REVIEW_REQUIRED", "Current approval is required for unresolved incidents"
                )
        records = db.scalars(
            select(Evidence)
            .where(
                Evidence.case_id == case.id,
                Evidence.state == "AVAILABLE",
            )
            .order_by(Evidence.id)
            .with_for_update()
        ).all()
        for record in records:
            record.state = "ARCHIVED"
            record.row_version += 1
        case.state = "ARCHIVED"
        updated(case)
        case_event(db, request, case.id, "CASE_ARCHIVED", user.id, reason=body.reason)
        return command_result(entry, False, response, CaseView, case)
