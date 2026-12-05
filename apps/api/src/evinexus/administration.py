"""Global account administration and session invalidation."""

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from .auth import FRESH, AuthError, lock_user, normalize_email, valid_email
from .authorization import can_access
from .ledger_core import SYSTEM_SCOPE, case_event, system_event
from .models import (
    Case,
    CaseMembership,
    InvestigationCreationGrant,
    Session,
    User,
    UserRoleEligibility,
)
from .operations_models import OperationalJob
from .preservation_models import Evidence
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
    Role,
    Version,
    authorized,
    command_result,
    conflict,
    paginate,
    receipt,
    require_version,
    unavailable,
)

router = APIRouter(prefix="/api/v1/admin")
GlobalRole = Literal["ADMINISTRATOR"] | Role


class AccountInput(Input):
    email: str = Field(min_length=1, max_length=254, json_schema_extra={"format": "email"})


class AccountStatusInput(Reason):
    status: Literal["ACTIVE", "DISABLED"]


class CreationGrantInput(Reason):
    enabled: bool = Field(strict=True)


class EligibilityInput(CreationGrantInput):
    role: GlobalRole


class AccountView(BaseModel):
    id: UUID
    created_at: datetime
    version: int
    email: str
    status: Literal["ACTIVE", "DISABLED", "INVITED"]
    roles: list[GlobalRole]
    can_create_investigation: bool


def require_admin(db, user, session=None, permission="account.manage"):
    if not can_access(db, user.id, permission):
        raise AuthError(403, "FORBIDDEN", "Permission denied")
    if session is not None and datetime.now(UTC) - session.authenticated_at >= FRESH:
        raise AuthError(403, "FRESH_AUTH_REQUIRED", "Fresh authentication required")


def account_view(db, row, response=None):
    roles = db.scalars(
        select(UserRoleEligibility.role_code)
        .where(
            UserRoleEligibility.user_id == row.id,
            UserRoleEligibility.revoked_at.is_(None),
        )
        .order_by(UserRoleEligibility.role_code)
    ).all()
    grant = db.scalar(
        select(InvestigationCreationGrant.id).where(
            InvestigationCreationGrant.user_id == row.id,
            InvestigationCreationGrant.revoked_at.is_(None),
        )
    )
    if response is not None:
        response.headers["ETag"] = f'"{row.row_version}"'
    return AccountView(
        id=row.id,
        created_at=row.created_at,
        version=row.row_version,
        email=row.email,
        status=row.status,
        roles=roles,
        can_create_investigation=row.status == "ACTIVE"
        and grant is not None
        and "INVESTIGATOR" in roles,
    )


@router.get("/users", operation_id="listUsers")
def list_users(
    request: Request,
    cookie: Cookie,
    limit: Limit = 50,
    cursor: Cursor = None,
    sort: Order = "newest",
) -> Page[AccountView]:
    with authorized(request, cookie) as (db, _, user):
        require_admin(db, user)
        return paginate(
            db,
            request,
            select(User),
            user.id,
            AccountView,
            (User.created_at, User.id),
            limit,
            cursor,
            sort,
            None,
            project=lambda row: account_view(db, row),
        )


@router.post("/users", status_code=201, operation_id="inviteUser")
def invite(
    body: AccountInput, request: Request, response: Response, cookie: Cookie, csrf: CSRF, key: Key
) -> AccountView:
    with authorized(request, cookie, csrf, mutation=True) as (db, session, actor):
        require_admin(db, actor, session)
        email = normalize_email(body.email)
        if not valid_email(email):
            raise AuthError(422, "VALIDATION_FAILED", "Email is invalid")
        normalized = AccountInput(email=email)
        entry, replay = receipt(db, request, actor.id, SYSTEM_SCOPE, key, normalized)
        if replay:
            return command_result(entry, True, response, AccountView)
        target_id = db.scalar(
            insert(User)
            .values(email=email)
            .on_conflict_do_nothing(
                index_elements=[User.email],
            )
            .returning(User.id)
        )
        if target_id is None:
            raise conflict()
        target = db.get(User, target_id)
        view = account_view(db, target, response)
        response.headers["Location"] = "/api/v1/admin/users"
        entry.response = {
            "body": view.model_dump(mode="json"),
            "headers": {"ETag": response.headers["ETag"], "Location": response.headers["Location"]},
        }
        system_event(db, request, "ACCOUNT_INVITED", actor.id, target_id=str(target.id))
        return view


def managed_target(db, actor, session, target_id, version):
    require_admin(db, actor, session, "eligibility.manage")
    if actor.id == target_id:
        raise AuthError(403, "FORBIDDEN", "Self changes are forbidden")
    target = lock_user(db, User.id == target_id)
    if target is None:
        raise unavailable()
    require_version(target, version)
    return target


def revoke_sessions(db, user_id, now):
    db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def cancel_case_job_access(db, user_id, case_id, now):
    evidence = select(Evidence.id).where(Evidence.case_id == case_id)
    db.execute(
        update(OperationalJob)
        .where(
            OperationalJob.requested_by == user_id,
            OperationalJob.evidence_id.in_(evidence),
            OperationalJob.state.in_(("QUEUED", "RUNNING", "RETRY_WAIT")),
        )
        .values(
            state="CANCELLED",
            finished_at=now,
            failure_code="ACCESS_REVOKED",
            fence=None,
            lease_until=None,
        )
    )


def retire_memberships(db, request, actor_id, target_id, now, role=None):
    query = select(CaseMembership).where(
        CaseMembership.user_id == target_id,
        CaseMembership.revoked_at.is_(None),
    )
    if role is not None:
        query = query.where(CaseMembership.role_code == role)
    rows = db.scalars(query.order_by(CaseMembership.case_id)).all()
    for membership in rows:
        case = db.get(Case, membership.case_id, with_for_update=True)
        membership.revoked_at, membership.revoked_by = now, actor_id
        case.row_version += 1
        case.updated_at = now
        cancel_case_job_access(db, target_id, case.id, now)
    for membership in rows:
        case_event(
            db,
            request,
            membership.case_id,
            "MEMBERSHIP_REVOKED",
            actor_id,
            user_id=str(target_id),
            role=membership.role_code,
        )


@router.put("/users/{userId}/status", operation_id="setAccountStatus")
def set_status(
    userId: UUID,
    body: AccountStatusInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> AccountView:
    with authorized(request, cookie, csrf, mutation=True, also_lock=userId) as (db, session, actor):
        target = managed_target(db, actor, session, userId, version)
        if target.status != body.status:
            if body.status == "ACTIVE" and not target.password_hash:
                raise conflict()
            now = datetime.now(UTC)
            target.status = body.status
            target.row_version += 1
            revoke_sessions(db, target.id, now)
            if target.status == "DISABLED":
                retire_memberships(db, request, actor.id, target.id, now)
            system_event(
                db,
                request,
                "ACCOUNT_STATUS_CHANGED",
                actor.id,
                target_id=str(target.id),
                status=target.status,
            )
        return account_view(db, target, response)


@router.put("/users/{userId}/eligibilities", operation_id="setEligibility")
def set_eligibility(
    userId: UUID,
    body: EligibilityInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> AccountView:
    with authorized(request, cookie, csrf, mutation=True, also_lock=userId) as (db, session, actor):
        target = managed_target(db, actor, session, userId, version)
        active = db.scalar(
            select(UserRoleEligibility).where(
                UserRoleEligibility.user_id == target.id,
                UserRoleEligibility.role_code == body.role,
                UserRoleEligibility.revoked_at.is_(None),
            )
        )
        if bool(active) != body.enabled:
            now = datetime.now(UTC)
            if body.enabled:
                if target.status == "DISABLED":
                    raise conflict()
                db.add(
                    UserRoleEligibility(user_id=target.id, role_code=body.role, granted_by=actor.id)
                )
            else:
                active.revoked_at, active.revoked_by = now, actor.id
                retire_memberships(db, request, actor.id, target.id, now, body.role)
            target.row_version += 1
            revoke_sessions(db, target.id, now)
            system_event(
                db,
                request,
                "ACCOUNT_ELIGIBILITY_CHANGED",
                actor.id,
                target_id=str(target.id),
                role=body.role,
                enabled=body.enabled,
            )
        return account_view(db, target, response)


@router.put("/users/{userId}/investigation-creation-grant", operation_id="setCreationGrant")
def set_creation_grant(
    userId: UUID,
    body: CreationGrantInput,
    request: Request,
    response: Response,
    cookie: Cookie,
    csrf: CSRF,
    version: Version = None,
) -> AccountView:
    with authorized(request, cookie, csrf, mutation=True, also_lock=userId) as (db, session, actor):
        target = managed_target(db, actor, session, userId, version)
        grant = db.scalar(
            select(InvestigationCreationGrant).where(
                InvestigationCreationGrant.user_id == target.id,
                InvestigationCreationGrant.revoked_at.is_(None),
            )
        )
        if bool(grant) != body.enabled:
            now = datetime.now(UTC)
            if body.enabled:
                db.add(InvestigationCreationGrant(user_id=target.id, issued_by=actor.id))
            else:
                grant.revoked_at = now
            target.row_version += 1
            revoke_sessions(db, target.id, now)
            system_event(
                db,
                request,
                "ACCOUNT_CREATION_GRANT_CHANGED",
                actor.id,
                target_id=str(target.id),
                enabled=body.enabled,
            )
        return account_view(db, target, response)
