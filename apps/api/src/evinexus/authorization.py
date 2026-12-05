"""Permission checks evaluated against current account, eligibility and membership."""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from .models import CaseMembership, RolePermission, User, UserRoleEligibility


def access_query(user_id: UUID, permission: str | None, case_id):
    scope = "CASE" if case_id is not None else "GLOBAL"
    query = (
        select(RolePermission.permission_code)
        .join(UserRoleEligibility, UserRoleEligibility.role_code == RolePermission.role_code)
        .join(User, User.id == UserRoleEligibility.user_id)
        .where(
            User.id == user_id,
            User.status == "ACTIVE",
            UserRoleEligibility.revoked_at.is_(None),
            RolePermission.scope == scope,
        )
    )
    if permission is not None:
        query = query.where(RolePermission.permission_code == permission)
    if case_id is not None:
        query = query.join(
            CaseMembership,
            and_(
                CaseMembership.role_code == RolePermission.role_code,
                CaseMembership.user_id == User.id,
            ),
        ).where(CaseMembership.case_id == case_id, CaseMembership.revoked_at.is_(None))
    return query


def can_access(db: Session, user_id: UUID, permission: str, *, case_id: UUID | None = None) -> bool:
    return db.scalar(select(access_query(user_id, permission, case_id).exists())) is True
