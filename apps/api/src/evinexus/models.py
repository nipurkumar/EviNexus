"""Identity and case records introduced by revision 0001_foundation."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )


class Identity:
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)


class Created:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Versioned:
    row_version: Mapped[int] = mapped_column(BigInteger, server_default=text("1"))


class User(Identity, Created, Versioned, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('INVITED','ACTIVE','DISABLED')", name="status"),
        CheckConstraint(
            "(status <> 'INVITED' OR password_hash IS NULL) AND "
            "(status <> 'ACTIVE' OR password_hash IS NOT NULL)",
            name="password_state",
        ),
        CheckConstraint(
            "email = lower(btrim(email)) AND char_length(email) BETWEEN 1 AND 254",
            name="normalized_email",
        ),
        CheckConstraint("row_version > 0", name="version"),
    )
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text, deferred=True, deferred_raiseload=True)
    status: Mapped[str] = mapped_column(String(16), server_default="INVITED")


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("code", "scope"),
        CheckConstraint(
            "(code = 'ADMINISTRATOR' AND scope = 'GLOBAL') OR "
            "(code IN ('INVESTIGATOR','FORENSIC_ANALYST','EVIDENCE_CUSTODIAN','AUDITOR') "
            "AND scope = 'CASE')",
            name="catalog_scope",
        ),
    )
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    scope: Mapped[str] = mapped_column(String(8))


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (
        UniqueConstraint("code", "scope"),
        CheckConstraint("scope IN ('GLOBAL','CASE')", name="scope"),
    )
    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    scope: Mapped[str] = mapped_column(String(8))


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (
        ForeignKeyConstraint(["role_code", "scope"], ["roles.code", "roles.scope"]),
        ForeignKeyConstraint(
            ["permission_code", "scope"], ["permissions.code", "permissions.scope"]
        ),
    )
    role_code: Mapped[str] = mapped_column(String(32), primary_key=True)
    permission_code: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    scope: Mapped[str] = mapped_column(String(8))


class UserRoleEligibility(Identity, Base):
    __tablename__ = "user_role_eligibilities"
    __table_args__ = (
        CheckConstraint("revoked_at IS NULL OR revoked_at >= granted_at", name="revocation_time"),
        CheckConstraint("(revoked_at IS NULL) = (revoked_by IS NULL)", name="revocation_actor"),
        Index(
            "uq_active_eligibility",
            "user_id",
            "role_code",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role_code: Mapped[str] = mapped_column(ForeignKey("roles.code"), index=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    granted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)


class InvestigationCreationGrant(Identity, Base):
    __tablename__ = "investigation_creation_grants"
    __table_args__ = (
        Index(
            "uq_active_investigation_grant",
            "user_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= issued_at", name="revocation_time"),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    issued_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Session(Identity, Created, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("octet_length(token_digest) = 32", name="token_digest_length"),
        CheckConstraint("octet_length(csrf_digest) = 32", name="csrf_digest_length"),
        CheckConstraint(
            "created_at <= authenticated_at AND authenticated_at <= last_seen_at "
            "AND last_seen_at < absolute_expires_at "
            "AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name="times",
        ),
        Index("ix_live_sessions_user", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_digest: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    csrf_digest: Mapped[bytes] = mapped_column(LargeBinary(32))
    authenticated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountToken(Identity, Created, Base):
    __tablename__ = "account_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('INVITE','RESET')", name="purpose"),
        CheckConstraint("octet_length(secret_digest) = 32", name="digest_length"),
        CheckConstraint(
            "expires_at > created_at AND (consumed_at IS NULL OR "
            "(consumed_at >= created_at AND consumed_at < expires_at)) "
            "AND (revoked_at IS NULL OR revoked_at >= created_at) "
            "AND (revoked_at IS NULL OR consumed_at IS NULL)",
            name="times",
        ),
        Index("ix_account_tokens_user_purpose_expiry", "user_id", "purpose", "expires_at"),
        Index(
            "uq_pending_account_token",
            "user_id",
            "purpose",
            unique=True,
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
    )
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    secret_digest: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    purpose: Mapped[str] = mapped_column(String(8))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CaseRecord(Identity, Created, Versioned):
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(4000))
    state: Mapped[str] = mapped_column(String(12), server_default="OPEN")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Investigation(CaseRecord, Base):
    __tablename__ = "investigations"
    __table_args__ = (
        CheckConstraint("state IN ('OPEN','CLOSED','ARCHIVED')", name="state"),
        CheckConstraint("row_version > 0 AND char_length(btrim(title)) > 0", name="record"),
        Index("ix_investigations_owner_time", "owner_id", "created_at", "id"),
        Index("ix_investigations_state_time", "state", "created_at", "id"),
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class Case(CaseRecord, Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("state IN ('OPEN','CLOSED','ARCHIVED')", name="state"),
        CheckConstraint("row_version > 0 AND char_length(btrim(title)) > 0", name="record"),
        Index("ix_cases_investigation_time", "investigation_id", "created_at", "id"),
        Index("ix_cases_state_time", "state", "created_at", "id"),
    )
    investigation_id: Mapped[UUID] = mapped_column(ForeignKey("investigations.id"))


class CaseMembership(Identity, Base):
    __tablename__ = "case_memberships"
    __table_args__ = (
        CheckConstraint("role_scope = 'CASE'", name="case_role"),
        ForeignKeyConstraint(["role_code", "role_scope"], ["roles.code", "roles.scope"]),
        CheckConstraint("revoked_at IS NULL OR revoked_at >= granted_at", name="revocation_time"),
        CheckConstraint("(revoked_at IS NULL) = (revoked_by IS NULL)", name="revocation_actor"),
        Index(
            "uq_active_membership",
            "case_id",
            "user_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
        Index(
            "ix_active_membership_user_case",
            "user_id",
            "case_id",
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), index=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role_code: Mapped[str] = mapped_column(String(32), index=True)
    role_scope: Mapped[str] = mapped_column(String(8), server_default="CASE")
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    granted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
