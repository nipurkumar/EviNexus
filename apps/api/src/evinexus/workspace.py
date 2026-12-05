"""Case-scoped workspace operations and command preconditions."""

import hashlib
import json
import unicodedata
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response, Security
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, tuple_, update

from .auth import (
    AuthError,
    active_session,
    cookie_scheme,
    csrf_scheme,
    lock_user,
    sign,
    signing_key,
)
from .authorization import access_query, can_access
from .ledger_core import case_event
from .models import (
    Case,
    CaseMembership,
    Investigation,
    InvestigationCreationGrant,
    User,
    UserRoleEligibility,
)
from .operations_models import OperationalJob
from .preservation_models import Acquisition, CommandReceipt, Evidence

router = APIRouter(prefix="/api/v1")
Cookie = Annotated[str | None, Security(cookie_scheme)]
CSRF = Annotated[str | None, Security(csrf_scheme)]
Version = Annotated[str | None, Header(alias="If-Match")]
Key = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$"),
]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=2048)]
Order = Literal["newest", "oldest"]
State = Literal["OPEN", "CLOSED", "ARCHIVED"]
Role = Literal["INVESTIGATOR", "FORENSIC_ANALYST", "EVIDENCE_CUSTODIAN", "AUDITOR"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*")
    @classmethod
    def safe_text(cls, value):
        if isinstance(value, str) and any(
            unicodedata.category(c) == "Cc" and c not in "\n\t\r" for c in value
        ):
            raise ValueError("invalid text")
        return value


class TitleInput(Input):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=4000)

    @field_validator("title")
    @classmethod
    def single_line(cls, value):
        if any(unicodedata.category(c) == "Cc" for c in value):
            raise ValueError("invalid title")
        return value


class Reason(Input):
    reason: str = Field(min_length=1, max_length=1000)


class LifecycleInput(Reason):
    action: Literal["close", "reopen", "archive"]


class CaseLifecycleInput(Reason):
    action: Literal["close", "reopen"]


class MembershipInput(Reason):
    role: Role


class Record(BaseModel):
    model_config = ConfigDict(from_attributes=True, validate_by_name=True)
    id: UUID
    created_at: datetime
    version: int = Field(validation_alias="row_version")
    title: str
    description: str | None
    state: State


class InvestigationView(Record):
    owner_id: UUID


class CaseView(Record):
    investigation_id: UUID


class MembershipView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    case_id: UUID
    user_id: UUID
    role: Role = Field(validation_alias="role_code")
    granted_at: datetime


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


def unavailable():
    return AuthError(404, "NOT_FOUND", "Resource unavailable")


def conflict():
    return AuthError(409, "STATE_CONFLICT", "Current state prevents this operation")


@contextmanager
def authorized(request, cookie, csrf=None, *, mutation=False, also_lock=None):
    with request.app.state.dependencies.sessions.begin() as db:
        locked_users = also_lock(db) if callable(also_lock) else also_lock
        session, user, now = active_session(
            db, request, cookie, csrf, mutation=mutation, also_lock=locked_users
        )
        session.last_seen_at = now
        yield db, session, user


def eligible(holder, user_id, role):
    return (
        select(UserRoleEligibility.id)
        .where(
            UserRoleEligibility.user_id == user_id,
            UserRoleEligibility.role_code == role,
            UserRoleEligibility.revoked_at.is_(None),
        )
        .correlate(holder)
        .exists()
    )


def updated(record):
    record.row_version += 1
    record.updated_at = datetime.now(UTC)


def require_version(record, version):
    if version is None:
        raise AuthError(428, "PRECONDITION_REQUIRED", "If-Match is required")
    if version != f'"{record.row_version}"':
        raise AuthError(412, "VERSION_CONFLICT", "Resource version changed")


def reply(response, record, schema, location=None):
    response.headers["ETag"] = f'"{record.row_version}"'
    if location:
        response.headers["Location"] = location
    return schema.model_validate(record)


def receipt(db, request, user_id, scope_id, key, body, version=None):
    operation = request.scope["route"].name
    identity = (user_id, scope_id, operation, key)
    payload = body.model_dump(mode="json")
    if "declared_mime_type" in payload and payload["declared_mime_type"] is None:
        del payload["declared_mime_type"]
    fingerprint = hashlib.sha256(
        json.dumps(
            [request.method, request.url.path, payload, version],
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).digest()
    existing = db.get(CommandReceipt, identity)
    now = datetime.now(UTC)
    if existing and existing.expires_at > now:
        if existing.request_sha256 != fingerprint:
            raise AuthError(409, "IDEMPOTENCY_CONFLICT", "Idempotency key has already been used")
        return existing, True
    if existing is None:
        existing = CommandReceipt(
            actor_id=user_id,
            scope_id=scope_id,
            operation=operation,
            key=key,
            request_sha256=fingerprint,
            expires_at=now + timedelta(days=7),
        )
        db.add(existing)
    else:
        existing.request_sha256 = fingerprint
        existing.expires_at = now + timedelta(days=7)
        existing.response = {}
    return existing, False


def command_result(entry, replay, response, schema, record=None, location=None):
    if replay:
        response.headers.update(entry.response["headers"])
        return schema.model_validate(entry.response["body"])
    result = reply(response, record, schema, location)
    entry.response = {
        "body": result.model_dump(mode="json"),
        "headers": {h: response.headers[h] for h in ("ETag", "Location") if h in response.headers},
    }
    return result


def paginate(
    db,
    request,
    query,
    user_id,
    schema,
    columns,
    limit,
    cursor,
    order,
    filters,
    *,
    project=None,
    project_page=None,
):
    scope = json.dumps([str(user_id), request.url.path, order, filters], sort_keys=True)
    key = signing_key(request.app.state.settings)
    timestamp, identifier = columns
    if cursor is not None:
        try:
            value, signature = cursor.rsplit(".", 1)
            expected = sign(key, "page", f"{scope}:{value}").hex()
            import hmac

            if not hmac.compare_digest(expected, signature):
                raise ValueError
            date, uid = value.split(",", 1)
            point = (
                int(date) if timestamp.type.python_type is int else datetime.fromisoformat(date),
                UUID(uid),
            )
        except ValueError:
            raise AuthError(400, "INVALID_CURSOR", "Cursor is invalid for this view") from None
        pair = tuple_(timestamp, identifier)
        query = query.where(pair < point if order == "newest" else pair > point)
    query = query.order_by(*(c.desc() if order == "newest" else c.asc() for c in columns))
    rows = db.scalars(query.limit(limit + 1)).all()
    convert = project or schema.model_validate
    page_rows = rows[:limit]
    items = project_page(page_rows) if project_page else [convert(row) for row in page_rows]
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        point = getattr(last, timestamp.key)
        encoded = point.isoformat() if isinstance(point, datetime) else str(point)
        value = f"{encoded},{getattr(last, identifier.key)}"
        next_cursor = f"{value}.{sign(key, 'page', f'{scope}:{value}').hex()}"
    return Page[schema](items=items, next_cursor=next_cursor)


def investigation_scope(user_id):
    assigned = (
        select(Case.id)
        .where(
            Case.investigation_id == Investigation.id,
            access_query(user_id, "case.read", Case.id).correlate(Case).exists(),
        )
        .correlate(Investigation)
        .exists()
    )
    return (Investigation.owner_id == user_id) | assigned


def lock_investigation(db, user_id, investigation_id):
    record = db.scalar(
        select(Investigation)
        .where(
            Investigation.id == investigation_id,
            Investigation.owner_id == user_id,
        )
        .with_for_update()
    )
    if record is None:
        raise unavailable()
    return record


def scoped_case(db, user_id, case_id, permission="case.read", *, lock=False):
    query = select(Case).where(
        Case.id == case_id,
        access_query(
            user_id,
            permission,
            Case.id,
        )
        .correlate(Case)
        .exists(),
    )
    result = db.scalar(query.with_for_update() if lock else query)
    if result is None:
        if permission != "case.read" and can_access(db, user_id, "case.read", case_id=case_id):
            raise AuthError(403, "FORBIDDEN", "Permission denied")
        raise unavailable()
    return result


@router.get("/investigations", operation_id="listInvestigations")
def investigations(
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: State | None = None,
) -> Page[InvestigationView]:
    with authorized(request, cookie) as (db, _, user):
        query = select(Investigation).where(investigation_scope(user.id))
        if state is not None:
            query = query.where(Investigation.state == state)
        return paginate(
            db,
            request,
            query,
            user.id,
            InvestigationView,
            (Investigation.created_at, Investigation.id),
            limit,
            cursor,
            sort,
            state,
        )


@router.post("/investigations", status_code=201, operation_id="createInvestigation")
def create_investigation(
    body: TitleInput, request: Request, response: Response, cookie: Cookie, csrf: CSRF, key: Key
) -> InvestigationView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        grant = db.scalar(
            select(InvestigationCreationGrant.id).where(
                InvestigationCreationGrant.user_id == user.id,
                InvestigationCreationGrant.revoked_at.is_(None),
                eligible(InvestigationCreationGrant, user.id, "INVESTIGATOR"),
            )
        )
        if grant is None:
            raise AuthError(403, "FORBIDDEN", "Investigation creation grant required")
        entry, replay = receipt(db, request, user.id, user.id, key, body)
        if replay:
            return command_result(entry, True, response, InvestigationView)
        record = Investigation(owner_id=user.id, **body.model_dump())
        db.add(record)
        db.flush()
        return command_result(
            entry, False, response, InvestigationView, record, f"/api/v1/investigations/{record.id}"
        )


@router.get("/investigations/{investigationId}", operation_id="getInvestigation")
def investigation(
    investigationId: UUID, request: Request, response: Response, cookie: Cookie
) -> InvestigationView:
    with authorized(request, cookie) as (db, _, user):
        record = db.scalar(
            select(Investigation).where(
                Investigation.id == investigationId,
                investigation_scope(user.id),
            )
        )
        if record is None:
            raise unavailable()
        return reply(response, record, InvestigationView)


@router.put("/investigations/{investigationId}", operation_id="editInvestigation")
def edit_investigation(
    investigationId: UUID,
    body: TitleInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> InvestigationView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        row = lock_investigation(db, user.id, investigationId)
        require_version(row, version)
        if row.state != "OPEN":
            raise conflict()
        row.title, row.description = body.title, body.description
        updated(row)
        return reply(response, row, InvestigationView)


@router.post(
    "/investigations/{investigationId}/transitions", operation_id="transitionInvestigation"
)
def transition_investigation(
    investigationId: UUID,
    body: LifecycleInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> InvestigationView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        row = lock_investigation(db, user.id, investigationId)
        entry, replay = receipt(db, request, user.id, row.id, key, body, version)
        if replay:
            return command_result(entry, True, response, InvestigationView)
        require_version(row, version)
        transition = {
            ("OPEN", "close"): "CLOSED",
            ("CLOSED", "reopen"): "OPEN",
            ("CLOSED", "archive"): "ARCHIVED",
        }
        state = transition.get((row.state, body.action))
        if state is None or (
            state != "OPEN"
            and db.scalar(
                select(Case.id)
                .where(
                    Case.investigation_id == row.id,
                    Case.state != "ARCHIVED" if state == "ARCHIVED" else Case.state == "OPEN",
                )
                .limit(1)
            )
        ):
            raise conflict()
        row.state = state
        updated(row)
        return command_result(entry, False, response, InvestigationView, row)


@router.post("/investigations/{investigationId}/cases", status_code=201, operation_id="createCase")
def create_case(
    investigationId: UUID,
    body: TitleInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
) -> CaseView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        parent = lock_investigation(db, user.id, investigationId)
        if not db.scalar(select(eligible(None, user.id, "INVESTIGATOR"))):
            raise AuthError(403, "FORBIDDEN", "Investigator eligibility required")
        entry, replay = receipt(db, request, user.id, parent.id, key, body)
        if replay:
            if not can_access(db, user.id, "case.read", case_id=UUID(entry.response["body"]["id"])):
                raise unavailable()
            return command_result(entry, True, response, CaseView)
        if parent.state != "OPEN":
            raise conflict()
        row = Case(investigation_id=parent.id, **body.model_dump())
        db.add(row)
        db.flush()
        db.add(
            CaseMembership(
                case_id=row.id, user_id=user.id, role_code="INVESTIGATOR", granted_by=user.id
            )
        )
        case_event(db, request, row.id, "CASE_CREATED", user.id)
        return command_result(entry, False, response, CaseView, row, f"/api/v1/cases/{row.id}")


@router.get("/cases", operation_id="listCases")
def cases(
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
    state: State | None = None,
    investigation_id: UUID | None = None,
) -> Page[CaseView]:
    with authorized(request, cookie) as (db, _, user):
        query = select(Case).where(
            access_query(user.id, "case.read", Case.id).correlate(Case).exists()
        )
        if state is not None:
            query = query.where(Case.state == state)
        if investigation_id is not None:
            query = query.where(Case.investigation_id == investigation_id)
        return paginate(
            db,
            request,
            query,
            user.id,
            CaseView,
            (Case.created_at, Case.id),
            limit,
            cursor,
            sort,
            [state, str(investigation_id)],
        )


@router.get("/cases/{caseId}", operation_id="getCase")
def case(caseId: UUID, request: Request, response: Response, cookie: Cookie) -> CaseView:
    with authorized(request, cookie) as (db, _, user):
        return reply(response, scoped_case(db, user.id, caseId), CaseView)


@router.put("/cases/{caseId}", operation_id="editCase")
def edit_case(
    caseId: UUID,
    body: TitleInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> CaseView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        row = scoped_case(db, user.id, caseId, "case.manage", lock=True)
        require_version(row, version)
        if row.state != "OPEN":
            raise conflict()
        row.title, row.description = body.title, body.description
        updated(row)
        case_event(db, request, row.id, "CASE_EDITED", user.id)
        return reply(response, row, CaseView)


@router.post("/cases/{caseId}/transitions", operation_id="transitionCase")
def transition_case(
    caseId: UUID,
    body: CaseLifecycleInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    key: Key,
    version: Version = None,
) -> CaseView:
    with authorized(request, cookie, csrf, mutation=True) as (db, _, user):
        case_row = scoped_case(db, user.id, caseId, "case.manage")
        parent = db.scalar(
            select(Investigation)
            .where(Investigation.id == case_row.investigation_id)
            .with_for_update()
        )
        row = scoped_case(db, user.id, caseId, "case.manage", lock=True)
        entry, replay = receipt(db, request, user.id, row.id, key, body, version)
        if replay:
            return command_result(entry, True, response, CaseView)
        require_version(row, version)
        if body.action == "close" and row.state == "OPEN":
            if db.scalar(
                select(Acquisition.id)
                .where(
                    Acquisition.case_id == row.id,
                    (Acquisition.state == "VERIFYING")
                    | (
                        Acquisition.state.in_(("CREATED", "STREAMING"))
                        & (Acquisition.expires_at > datetime.now(UTC))
                    ),
                )
                .limit(1)
            ):
                raise conflict()
            row.state = "CLOSED"
        elif body.action == "reopen" and row.state == "CLOSED" and parent.state == "OPEN":
            row.state = "OPEN"
        else:
            raise conflict()
        updated(row)
        case_event(
            db, request, row.id, "CASE_TRANSITION", user.id, state=row.state, reason=body.reason
        )
        return command_result(entry, False, response, CaseView, row)


@router.get("/cases/{caseId}/memberships", operation_id="listMemberships")
def memberships(
    caseId: UUID,
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[MembershipView]:
    with authorized(request, cookie) as (db, _, user):
        scoped_case(db, user.id, caseId, "membership.manage")
        query = select(CaseMembership).where(
            CaseMembership.case_id == caseId, CaseMembership.revoked_at.is_(None)
        )
        return paginate(
            db,
            request,
            query,
            user.id,
            MembershipView,
            (CaseMembership.granted_at, CaseMembership.user_id),
            limit,
            cursor,
            sort,
            None,
        )


def change_membership(db, user, case_id, target_id, version, role):
    row = scoped_case(db, user.id, case_id, "membership.manage", lock=True)
    require_version(row, version)
    if user.id == target_id:
        raise AuthError(403, "FORBIDDEN", "Self changes are forbidden")
    if row.state != "OPEN":
        raise conflict()
    existing = db.scalar(
        select(CaseMembership).where(
            CaseMembership.case_id == case_id,
            CaseMembership.user_id == target_id,
            CaseMembership.revoked_at.is_(None),
        )
    )
    if role is not None:
        target = lock_user(db, User.id == target_id)
        if (
            not target
            or target.status != "ACTIVE"
            or not db.scalar(select(eligible(None, target_id, role)))
        ):
            raise AuthError(409, "STATE_CONFLICT", "Account is ineligible for this role")
        if existing and existing.role_code == role:
            return row, existing
    elif existing is None:
        raise unavailable()
    if existing:
        existing.revoked_at = datetime.now(UTC)
        existing.revoked_by = user.id
        db.execute(
            update(OperationalJob)
            .where(
                OperationalJob.requested_by == target_id,
                OperationalJob.evidence_id.in_(
                    select(Evidence.id).where(Evidence.case_id == case_id)
                ),
                OperationalJob.state.in_(("QUEUED", "RUNNING", "RETRY_WAIT")),
            )
            .values(
                state="CANCELLED",
                failure_code="ACCESS_REVOKED",
                finished_at=datetime.now(UTC),
                fence=None,
                lease_until=None,
            )
        )
        db.flush()
    if role is not None:
        existing = CaseMembership(
            case_id=case_id, user_id=target_id, role_code=role, granted_by=user.id
        )
        db.add(existing)
        db.flush()
    updated(row)
    return row, existing


@router.put("/cases/{caseId}/memberships/{userId}", operation_id="setMembership")
def put_membership(
    caseId: UUID,
    userId: UUID,
    body: MembershipInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> MembershipView:
    with authorized(request, cookie, csrf, mutation=True, also_lock=userId) as (db, _, user):
        row, item = change_membership(db, user, caseId, userId, version, body.role)
        case_event(
            db,
            request,
            caseId,
            "MEMBERSHIP_SET",
            user.id,
            user_id=str(userId),
            role=body.role,
            reason=body.reason,
        )
        response.headers["ETag"] = f'"{row.row_version}"'
        return MembershipView.model_validate(item)


@router.post(
    "/cases/{caseId}/memberships/{userId}/revocation",
    status_code=204,
    operation_id="revokeMembership",
)
def revoke_membership(
    caseId: UUID,
    userId: UUID,
    body: Reason,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> None:
    with authorized(request, cookie, csrf, mutation=True, also_lock=userId) as (db, _, user):
        row, _ = change_membership(db, user, caseId, userId, version, None)
        case_event(
            db,
            request,
            caseId,
            "MEMBERSHIP_REVOKED",
            user.id,
            user_id=str(userId),
            reason=body.reason,
        )
        response.headers["ETag"] = f'"{row.row_version}"'
