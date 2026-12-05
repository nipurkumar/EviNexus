"""Preservation records and durable command/task receipts."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .models import Base, Created, Identity, Versioned

MAX_BYTES = 256 * 1024 * 1024
ACTIVE_ATTEMPTS = ("CREATED", "STREAMING", "VERIFYING")


class CommandReceipt(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (CheckConstraint("octet_length(request_sha256) = 32", name="digest"),)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    scope_id: Mapped[UUID] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(String(80), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    request_sha256: Mapped[bytes] = mapped_column(LargeBinary)
    response: Mapped[dict] = mapped_column(JSONB, default=dict)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Evidence(Identity, Created, Versioned, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        UniqueConstraint("id", "case_id"),
        CheckConstraint(
            "state IN ('PENDING','INCOMPLETE','AVAILABLE','UNAVAILABLE','QUARANTINED','ARCHIVED')",
            name="state",
        ),
        Index("ix_evidence_case_order", "case_id", "created_at", "id"),
    )
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(String(200))
    state: Mapped[str] = mapped_column(String(16), server_default="PENDING")


class AcquisitionFacts(Identity, Created, Base):
    __tablename__ = "acquisition_facts"
    __table_args__ = (
        UniqueConstraint("id", "evidence_id"),
        CheckConstraint(f"declared_size_bytes BETWEEN 0 AND {MAX_BYTES}", name="declared_size"),
        CheckConstraint(
            "declared_sha256 IS NULL OR octet_length(declared_sha256) = 32", name="declared_digest"
        ),
    )
    evidence_id: Mapped[UUID] = mapped_column(ForeignKey("evidence.id"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("sessions.id"))
    filename: Mapped[str] = mapped_column(String(255))
    declared_source: Mapped[str] = mapped_column(String(500))
    method: Mapped[str] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(2000))
    declared_size_bytes: Mapped[int] = mapped_column(BigInteger)
    declared_sha256: Mapped[bytes | None] = mapped_column(LargeBinary)
    declared_mime_type: Mapped[str | None] = mapped_column(String(127))


class Acquisition(Base):
    __tablename__ = "acquisition_workflows"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "evidence_id"], ["acquisition_facts.id", "acquisition_facts.evidence_id"]
        ),
        ForeignKeyConstraint(["evidence_id", "case_id"], ["evidence.id", "evidence.case_id"]),
        UniqueConstraint("bucket", "object_key"),
        CheckConstraint(
            "state IN ('CREATED','STREAMING','VERIFYING','COMPLETE','INTERRUPTED','FAILED_PERSISTENCE','MISMATCH','EXPIRED')",
            name="state",
        ),
        Index(
            "uq_acquisition_active",
            "evidence_id",
            unique=True,
            postgresql_where=text("state IN ('CREATED','STREAMING','VERIFYING')"),
        ),
        Index("ix_acquisition_expiry", "state", "expires_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_id: Mapped[UUID] = mapped_column()
    case_id: Mapped[UUID] = mapped_column(index=True)
    state: Mapped[str] = mapped_column(String(20), server_default="CREATED")
    bucket: Mapped[str] = mapped_column(String(63))
    object_key: Mapped[str] = mapped_column(String(96))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(32))
    accepted_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    accepting_session_id: Mapped[UUID | None] = mapped_column(ForeignKey("sessions.id"))
    acceptance_reason: Mapped[str | None] = mapped_column(String(1000))


class StreamFacts(Base):
    __tablename__ = "acquisition_stream_facts"
    __table_args__ = (
        CheckConstraint("octet_length(sha256) = 32", name="digest"),
        CheckConstraint(f"size_bytes BETWEEN 0 AND {MAX_BYTES}", name="size"),
    )
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("acquisition_workflows.id"), primary_key=True
    )
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EvidenceObject(Base):
    __tablename__ = "evidence_objects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "evidence_id"], ["acquisition_facts.id", "acquisition_facts.evidence_id"]
        ),
        UniqueConstraint("attempt_id", "evidence_id"),
        UniqueConstraint("storage_namespace", "bucket", "object_key", "version_id"),
        CheckConstraint("length(version_id) > 0 AND version_id <> 'null'", name="version"),
        CheckConstraint("octet_length(sha256) = 32", name="digest"),
        CheckConstraint(f"size_bytes BETWEEN 0 AND {MAX_BYTES}", name="size"),
    )
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("acquisition_stream_facts.attempt_id"), primary_key=True
    )
    evidence_id: Mapped[UUID] = mapped_column(index=True)
    storage_namespace: Mapped[str] = mapped_column(String(253))
    bucket: Mapped[str] = mapped_column(String(63))
    object_key: Mapped[str] = mapped_column(String(96))
    version_id: Mapped[str] = mapped_column(String(256))
    sha256: Mapped[bytes] = mapped_column(LargeBinary)
    size_bytes: Mapped[int] = mapped_column(BigInteger)


class Publication(Base):
    __tablename__ = "evidence_publications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["attempt_id", "evidence_id"],
            ["evidence_objects.attempt_id", "evidence_objects.evidence_id"],
        ),
    )
    evidence_id: Mapped[UUID] = mapped_column(ForeignKey("evidence.id"), primary_key=True)
    attempt_id: Mapped[UUID] = mapped_column(unique=True)
    accepted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReadObservation(Identity, Created, Base):
    __tablename__ = "evidence_read_observations"
    __table_args__ = (
        CheckConstraint("outcome IN ('MATCH','MISMATCH','UNAVAILABLE')", name="outcome"),
    )
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("evidence_objects.attempt_id"), index=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    correlation_id: Mapped[UUID] = mapped_column()
    outcome: Mapped[str] = mapped_column(String(16))


class VerificationDispatch(Base):
    __tablename__ = "verification_outbox"
    __table_args__ = (
        Index(
            "ix_verification_outbox_due",
            "available_at",
            postgresql_where=text("finished_at IS NULL"),
        ),
    )
    attempt_id: Mapped[UUID] = mapped_column(
        ForeignKey("acquisition_workflows.id"), primary_key=True
    )
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    worker_token: Mapped[UUID | None] = mapped_column()
    attempt_count: Mapped[int] = mapped_column(Integer, server_default="0")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EvidenceIncident(Identity, Created, Base):
    __tablename__ = "evidence_incidents"
    __table_args__ = (
        Index(
            "uq_evidence_open_incident",
            "evidence_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
    )
    evidence_id: Mapped[UUID] = mapped_column(ForeignKey("evidence.id"))
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("acquisition_workflows.id"))
    code: Mapped[str] = mapped_column(String(32))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def duplicate_candidates(evidence_id, case_id, sha256, size_bytes):
    return (
        select(Evidence)
        .join(Publication, Publication.evidence_id == Evidence.id)
        .join(EvidenceObject, EvidenceObject.attempt_id == Publication.attempt_id)
        .where(
            Evidence.case_id == case_id,
            Evidence.id != evidence_id,
            Evidence.state.in_(("AVAILABLE", "ARCHIVED")),
            EvidenceObject.sha256 == sha256,
            EvidenceObject.size_bytes == size_bytes,
        )
    )
